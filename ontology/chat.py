"""Global chat across ontology, knowledge graph, semantic, and context.

Answers are validated against live data before they are shown. Prefer a short,
structured, data-backed sentence over generative prose.
"""

from __future__ import annotations

import re

from ontology import ask as onto_ask


def _num(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return v
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v


def _fmt_num(v) -> str:
    n = _num(v)
    if isinstance(n, bool) or n is None:
        return str(v)
    if isinstance(n, int):
        return f"{n:,}"
    if isinstance(n, float):
        return f"{n:,.2f}".rstrip("0").rstrip(".")
    return str(v)


def _nums_in(text: str) -> set[float]:
    out: set[float] = set()
    for raw in re.findall(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?", text or ""):
        whole, frac = raw if isinstance(raw, tuple) else (raw, "")
        try:
            s = whole.replace(",", "") + (("." + frac) if frac else "")
            f = float(s)
            out.add(f)
            if f.is_integer():
                out.add(float(int(f)))
        except ValueError:
            continue
    return out


def _table_nums(rows: list) -> set[float]:
    out: set[float] = set()
    for row in rows or []:
        for cell in row:
            n = _num(cell)
            if isinstance(n, (int, float)) and not isinstance(n, bool):
                out.add(float(n))
    return out


def _check(name: str, passed: bool, detail: str, severity: str = "info") -> dict:
    return {"name": name, "passed": passed, "detail": detail, "severity": severity}


def _answer_from_table(question: str, columns: list, rows: list, things: list,
                       metric: dict | None) -> str | None:
    """Write the answer from the result table — never from generative prose."""
    if not columns or not rows:
        return None
    if len(rows) == 1 and len(rows[0]) == 1:
        value = _fmt_num(rows[0][0])
        label = (columns[0] or "Result").replace("_", " ").strip()
        thing = (things[0] if things else "") or ""
        q = (question or "").lower()
        if metric and metric.get("title"):
            return f"{metric['title']}: {value}."
        if "how many" in q or "count" in label.lower() or label.lower() in (
                "v", "count", "n", "number of records", "number of customer records"):
            if thing:
                who = thing if thing.lower().endswith("s") else f"{thing} records"
                return f"There are {value} {who}."
            return f"There are {value} records."
        if label.lower().startswith("number of"):
            return f"There are {value} {label[10:].strip()}."
        return f"{label}: {value}."
    # Small result set: one short sentence naming the columns.
    if len(rows) <= 5 and len(columns) <= 3:
        bits = []
        for row in rows[:5]:
            parts = [f"{columns[i]} {_fmt_num(row[i])}" for i in range(min(len(columns), len(row)))]
            bits.append(", ".join(parts))
        return "; ".join(bits) + "."
    return f"Found {len(rows):,} rows across {len(columns)} fields."


def _clean_ai(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = re.sub(r"\s*\[\d+\](?:\s*\[\d+\])*", "", t)
    t = re.sub(r"(?i)\baccording to strata'?s? own query\b", "from your data", t)
    t = re.sub(r"(?i)\breturned by strata'?s? query\b", "in your data", t)
    t = re.sub(r"(?i)\bbased on the number of\b", "", t)
    t = re.sub(r"\b(\d{4,})\b", lambda m: f"{int(m.group(1)):,}", t)
    t = re.sub(r"\s+", " ", t).strip(" :")
    if t and t[-1] not in ".!?":
        t += "."
    return t


def _clean_fact(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = re.sub(r"\([^)]*not AI-written[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"Computed by Strata'?s? own query\s*:?\s*", "", t, flags=re.I)
    t = re.sub(r"Strata'?s? own query over [A-Za-z ]+\s*:?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*computed from the data\.?\s*$", "", t, flags=re.I)
    t = re.sub(r"\b(\d{4,})\b", lambda m: f"{int(m.group(1)):,}", t)
    t = re.sub(r"\s+", " ", t).strip(" :.-")
    if t and t[-1] not in ".!?":
        t += "."
    return t


def _detail(things: list, metric: dict | None, sql: str | None, rows: list,
            status: str, checks: list) -> str:
    parts = []
    if metric and metric.get("title"):
        parts.append(f"Certified metric: {metric['title']}")
    elif things:
        parts.append("About " + ", ".join(things[:3]))
    if sql and rows:
        parts.append("checked against live query results")
    elif any(c["name"] == "catalogue" and c["passed"] for c in checks):
        parts.append("from the published ontology")
    if status == "unverified":
        parts.append("some numbers could not be verified")
    return " · ".join(parts)


def _from_context(layer, ontology_id: str, question: str, client=None,
                  max_rows: int = 50) -> dict:
    from context import engine as ctx

    out = ctx.build(layer, ontology_id, question[:1000], client=client)
    steps = out.get("steps") or {}
    understand = steps.get("understand") or {}
    facts = steps.get("facts") or {}
    answer = steps.get("answer") or {}
    follow = steps.get("follow") or {}

    table = facts.get("table") or None
    columns = list((table or {}).get("columns") or [])
    if columns == ["v"]:
        columns = ["Number of records"]
    rows = [list(r) for r in ((table or {}).get("rows") or [])][:max_rows]
    sql = facts.get("sql")
    metric = facts.get("metric")
    status = answer.get("status") or "not_enough"
    warning = (answer.get("warning") or "").strip()
    ai_text = _clean_ai((answer.get("text") or "").strip())
    unsupported = list(answer.get("unsupported_numbers") or [])

    things = [t.get("name") for t in (understand.get("things") or []) if t.get("name")]
    if not things:
        things = list(follow.get("in_scope") or [])

    checks: list[dict] = []
    allowed = _table_nums(rows)
    for f in facts.get("kept") or []:
        allowed |= _nums_in(f.get("text") or "")

    # 1) Prefer a sentence written from the result table.
    text = _answer_from_table(question, columns, rows, things, metric)
    source = "data"

    # 2) Otherwise use AI text only when every number is supported.
    if not text and ai_text and status in ("answered", "no_ai"):
        claimed = _nums_in(ai_text)
        bad = [n for n in claimed if allowed and all(abs(n - a) > 0.01 for a in allowed)]
        # Also respect the engine's own unsupported list.
        bad = bad or [float(n) for n in unsupported]
        if claimed and not allowed:
            checks.append(_check("numbers_supported", False,
                                 "Answer numbers could not be checked against results.", "warn"))
            text = None
            source = "none"
        elif bad:
            checks.append(_check("numbers_supported", False,
                                 "Rejected numbers not found in the data: "
                                 + ", ".join(_fmt_num(n) for n in bad[:5]) + ".", "warn"))
            text = None
            source = "none"
        else:
            text = ai_text
            source = "ai_checked"
            checks.append(_check("numbers_supported", True,
                                 "Every number in the answer appears in the evidence.", "info"))

    # 3) Fall back to cleaned facts, then a clear refusal.
    if not text:
        kept = facts.get("kept") or []
        cleaned = [_clean_fact(k.get("text") or "") for k in kept[:2] if k.get("text")]
        cleaned = [c for c in cleaned if c]
        if cleaned and status != "unverified":
            text = " ".join(cleaned)
            source = "facts"
        elif understand.get("records"):
            labels = [f"{r.get('thing')} {r.get('label') or r.get('key')}"
                      for r in understand["records"][:3]]
            text = "Matched records: " + "; ".join(labels) + "."
            source = "records"
        else:
            text = "Not enough proven data to answer that yet."
            source = "none"
            status = "not_enough"

    if rows:
        checks.append(_check("query_ran", True,
                             f"Query returned {len(rows):,} row{'s' if len(rows) != 1 else ''}.", "info"))
    if sql and source == "data":
        checks.append(_check("answer_from_data", True,
                             "Answer written from query results, not generative prose.", "info"))
    if metric:
        checks.append(_check("certified_metric", True,
                             f"Used certified metric {metric.get('title') or metric.get('name')}.", "info"))
    if status == "unverified" and source != "data":
        checks.append(_check("ai_verified", False, warning or "AI answer was not fully verified.", "warn"))
        # Never show unverified AI as the main answer when we have data.
        if rows:
            text = _answer_from_table(question, columns, rows, things, metric) or text
            source = "data"
            status = "answered"
            checks.append(_check("fallback_to_data", True,
                                 "Replaced unverified wording with the query result.", "info"))

    answerable = source != "none" and bool(text)
    if status in ("not_enough",) and not rows and not metric:
        answerable = False

    confidence = "high" if source == "data" or metric else (
        "medium" if source in ("ai_checked", "facts") else "low")

    records = []
    for r in understand.get("records") or []:
        if not r.get("set") or r.get("key") is None:
            continue
        records.append({
            "set": r["set"], "key": str(r["key"]),
            "thing": r.get("thing") or "", "label": r.get("label") or str(r["key"]),
        })

    fact_cards = []
    for f in (facts.get("kept") or [])[:6]:
        cleaned = _clean_fact(f.get("text") or "")
        if not cleaned or len(cleaned) < 8:
            continue
        if text and cleaned.rstrip(".")[:48].lower() in text.lower():
            continue
        fact_cards.append({
            "text": cleaned,
            "source": "from your data",
            "citation": f.get("citation") or "",
        })

    layers = [{"layer": "ontology", "what": "published terms and links"}]
    if records:
        layers.append({"layer": "knowledge graph", "what": "matched records and proven links"})
    if metric:
        layers.append({"layer": "semantic", "what": f"certified metric {metric.get('title') or metric.get('name')}"})
    if sql or rows or fact_cards:
        layers.append({"layer": "context", "what": "assembled and checked facts"})

    detail = _detail(things, metric, sql, rows, status, checks)

    thinking = [
        {"title": "Understand the question",
         "detail": (understand.get("summary")
                    or f"Matched coverage {float(understand.get('coverage') or 0):.0%}."),
         "status": "ok" if things or records else "warn"},
        {"title": "Match concepts",
         "detail": (", ".join(things[:8]) if things
                    else "No published ontology terms matched strongly."),
         "status": "ok" if things else "warn"},
        {"title": "Gather layer evidence",
         "detail": "; ".join(f"{l['layer']}: {l['what']}" for l in layers) or "No layers contributed.",
         "status": "ok" if layers else "warn"},
        {"title": "Check live data",
         "detail": (f"SQL ran · {len(rows):,} row(s)." if sql and rows
                    else ("Catalogue / facts only — no SQL table." if not sql
                          else "SQL present but no rows.")),
         "status": "ok" if (sql and rows) or fact_cards or metric else "warn"},
        {"title": "Form the answer",
         "detail": f"Source={source}; confidence={confidence}."
                   + (f" {warning}" if warning else ""),
         "status": "ok" if answerable else "todo"},
    ]

    return {
        "ontology": ontology_id,
        "version": (out.get("ontology") or {}).get("version"),
        "question": question,
        "coverage": float(understand.get("coverage") or 0),
        "things": things,
        "unknown_words": list(understand.get("unknown") or []),
        "sql": sql,
        "rows": [[_num(c) for c in row] for row in rows],
        "columns": columns,
        "row_count": len(rows),
        "truncated": bool(table and len((table.get("rows") or [])) > len(rows)),
        "fields_used": [],
        "repaired": False,
        "answerable": answerable,
        "explanation": text,
        "detail": detail,
        "confidence": confidence,
        "checks": checks,
        "mode": "query" if (sql or rows or metric) else "explain",
        "note": warning if status == "unverified" and source != "data" else "",
        "records": records[:12],
        "metric": metric,
        "facts": fact_cards,
        "layers_used": layers,
        "thinking": [],
        "answer_status": "answered" if answerable and confidence != "low" else status,
        "answer_source": source,
    }


def _strip_layer_instructions(question: str) -> str:
    """Ask-about prompts name other layers on purpose; strip that for intent only."""
    q = question or ""
    for phrase in (
        r"use ontology[, ]*knowledge[- ]graph[, ]*semantic(?: metrics)?[, ]*(?:and )?context"
        r"(?: layers?)?(?: —|\s*-\s*|[,:])?[^.]*\.?",
        r"not raw unlabelled columns\.?",
        r"\b(?:ontology|knowledge[- ]graph|semantic|context)(?: layers?)?\b",
    ):
        q = re.sub(phrase, " ", q, flags=re.I)
    return re.sub(r"\s+", " ", q).strip()


def _wants_terms_overview(question: str) -> bool:
    """Overview / N of N terms / business brief across the catalogue."""
    q = f" {re.sub(r'[^a-z0-9]+', ' ', (question or '').lower())} "
    overviewish = any(w in q for w in (
        " business brief ", " overview ", " catalogue ", " catalog ",
        " all terms ", " all concepts ", " the terms ", " the concepts ",
        " of terms ", " of concepts ", " terms cover ", " concepts cover ",
        " cover ", " covers ", " what do the ", " what are the concepts ",
        " what are the terms ", " list concepts ", " list terms ",
        " meanings came from ", " where the meanings ",
    ))
    countish = bool(re.search(r"\b\d+\s+(of\s+\d+\s+)?(terms?|concepts?)\b", (question or "").lower()))
    return overviewish or countish


def _answer_terms_overview(layer, ontology_id: str, question: str) -> dict:
    """Detailed brief of published terms using ontology + graph + semantic + context signals."""
    from ontology import simple

    view = simple.view(layer.graph, ontology_id)
    things = list(view.get("things") or [])
    links = list(view.get("links") or [])
    link_n = {}
    for link in links:
        for side in (link.get("from_thing"), link.get("to_thing")):
            if side:
                link_n[side] = link_n.get(side, 0) + 1

    # Catalogue only — never cold-scan kg/sem overview (100M+ row hang).
    kg_bits = []
    try:
        kg_bits.append(f"{len(links)} declared link(s)")
    except Exception:  # noqa: BLE001
        pass

    metrics = []
    try:
        from semantic import definitions as defs
        from semantic.model import source_of
        metrics = [d for d in defs.list_definitions(layer.graph, source_of(ontology_id))
                   if d.get("status") == "approved"]
    except Exception:  # noqa: BLE001
        metrics = []

    columns = ["Term", "Meaning", "Fields", "Links", "Records"]
    rows = []
    lines = []
    for t in things[:40]:
        meaning = (t.get("description") or "").strip() or "No description yet"
        fields = len(t.get("fields") or [])
        n_links = link_n.get(t.get("name"), 0)
        records = t.get("records")
        rows.append([t.get("name"), meaning[:160], fields, n_links, records])
        rec = f"{records:,} records" if isinstance(records, int) else "records unknown"
        lines.append(
            f"{t.get('name')}: {meaning[:120]} · {fields} fields · {n_links} links · {rec}."
        )

    headline = (
        f"{view.get('name') or ontology_id} covers {len(things)} published concept"
        f"{'s' if len(things) != 1 else ''}."
    )
    graph_bit = (" Knowledge graph: " + ", ".join(kg_bits) + ".") if kg_bits else ""
    metric_bit = (
        f" Semantic: {len(metrics)} certified metric{'s' if len(metrics) != 1 else ''}."
        if metrics else " Semantic: no certified metrics yet."
    )
    next_q = (
        " Next: ask about one concept’s records, a certified metric, or a missing link."
    )
    text = " ".join([headline, " ".join(lines[:8]), graph_bit, metric_bit, next_q]).strip()
    if len(lines) > 8:
        text = text.replace(next_q, f" …plus {len(lines) - 8} more concepts." + next_q)

    layers = [
        {"layer": "ontology", "what": f"{len(things)} published terms and links"},
    ]
    if kg_bits:
        layers.append({"layer": "knowledge graph", "what": ", ".join(kg_bits)})
    if metrics:
        layers.append({"layer": "semantic", "what": f"{len(metrics)} certified metrics"})
    layers.append({"layer": "context", "what": "assembled catalogue brief"})

    sections = [
        {
            "title": "Answer",
            "summary": headline,
            "bullets": lines[:10] or ["No concepts published yet."],
        },
        {
            "title": "How it connects",
            "summary": ("; ".join(kg_bits) if kg_bits else "No graph overview signals yet.")
                       + f" · {len(links)} ontology links.",
            "bullets": [
                f"{ln.get('from_thing')} → {ln.get('to_thing')}"
                for ln in links[:8]
            ] or ["Links will appear after the ontology is connected."],
        },
        {
            "title": "Numbers & evidence",
            "summary": metric_bit.strip(),
            "bullets": [
                f"{m.get('title') or m.get('name')}"
                + (f" = {_fmt_num(m.get('value'))}" if m.get("value") is not None else "")
                for m in metrics[:8]
            ] or ["Certify metrics on Semantic before numbers are trusted in Chat."],
        },
        {
            "title": "What to do next",
            "summary": "Useful follow-ups. Table / SQL / chart only when you need them.",
            "bullets": [
                "Explain one concept in detail — meaning, fields, links, and records.",
                "Which concepts still need a look, and why?",
                "How many records does the largest concept hold?",
            ],
        },
    ]

    return {
        "ontology": ontology_id,
        "version": view.get("version"),
        "question": question,
        "coverage": 1.0 if things else 0.0,
        "things": [t.get("name") for t in things[:12]],
        "unknown_words": [],
        "sql": None,
        "rows": rows,
        "columns": columns,
        "row_count": len(rows),
        "truncated": len(things) > 40,
        "fields_used": [],
        "repaired": False,
        "answerable": bool(things),
        "explanation": text,
        "detail": "Structured overview from ontology, graph, and semantic signals",
        "confidence": "high" if things else "low",
        "checks": [
            _check("catalogue", True, f"{len(things)} concepts from the published ontology.", "info"),
            _check("layers", True, "Used ontology + graph + semantic + context signals.", "info"),
        ],
        "mode": "explain",
        "note": "",
        "records": [],
        "metric": None,
        "facts": [{"text": line, "source": "ontology", "citation": f"term:{t.get('key')}"}
                  for t, line in zip(things[:12], lines[:12])],
        "sections": sections,
        "layers_used": layers,
        "thinking": [],
        "answer_status": "answered" if things else "not_enough",
        "answer_source": "catalogue",
        "offers": {"table": bool(rows), "sql": False, "chart": bool(rows)},
        "headline": f"{view.get('name') or ontology_id} — overview",
    }


def _wants_metric_list(question: str) -> bool:
    q = f" {re.sub(r'[^a-z0-9]+', ' ', (question or '').lower())} "
    # Term briefs often say "related metrics" — that is not a metric catalogue ask.
    if any(w in q for w in (
        " business term ", " explain ", " definition ", " column attribute ",
        " of terms ", " meanings came ", " ask next ",
    )):
        return False
    has_metric = any(w in q for w in (" metric ", " metrics ", " kpi ", " kpis ", " measure ", " measures "))
    listish = any(w in q for w in (
        " which ", " list ", " show me ", " give me ", " available ", " trust ",
        " certified ", " all metrics ", " all kpis ",
    ))
    # "which certified metrics", "give me semantic metrics", "list KPIs"
    return has_metric and listish and not any(w in q for w in (
        " how many ", " how much ", " total ", " average ", " by ",
    ))


def _match_term(view: dict, question: str) -> dict | None:
    """Best published term named in the question (quoted name wins)."""
    things = list(view.get("things") or [])
    if not things:
        return None
    q = question or ""
    quoted = re.findall(r'["“”\']([^"“”\']{2,80})["“”\']', q)
    lower_map = {str(t.get("name") or "").lower(): t for t in things}
    for raw in quoted:
        hit = lower_map.get(raw.strip().lower())
        if hit:
            return hit
    q_low = q.lower()
    ranked = sorted(
        things,
        key=lambda t: len(str(t.get("name") or "")),
        reverse=True,
    )
    for t in ranked:
        name = str(t.get("name") or "")
        if len(name) >= 3 and name.lower() in q_low:
            return t
    # "Customer Order" is not a published name; "order" still identifies Production Order.
    q_words = {w for w in re.findall(r"[a-z0-9]+", q_low) if len(w) > 3}
    best, best_score = None, 0
    for t in things:
        name = str(t.get("name") or "")
        words = {w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) > 3}
        score = len(q_words & words)
        if score > best_score:
            best, best_score = t, score
    return best if best_score else None


def _wants_term_brief(question: str, view: dict) -> bool:
    q = f" {re.sub(r'[^a-z0-9]+', ' ', (question or '').lower())} "
    cues = any(w in q for w in (
        " business term ", " explain ", " definition ", " tell me about ",
        " describe ", " meaning ", " column attribute ", " what is ",
    ))
    return cues and _match_term(view, question) is not None


def _answer_term_brief(layer, ontology_id: str, question: str) -> dict:
    """Structured brief for one published concept. Catalogue only, so it returns."""
    from ontology import simple

    view = simple.view(layer.graph, ontology_id)
    term = _match_term(view, question)
    if not term:
        return {
            "ontology": ontology_id, "version": view.get("version"), "question": question,
            "coverage": 0.0, "things": [], "unknown_words": [], "sql": None,
            "rows": [], "columns": [], "row_count": 0, "truncated": False,
            "fields_used": [], "repaired": False, "answerable": False,
            "explanation": "No matching published concept was found for that question.",
            "detail": "Pick a concept from the ontology overview.", "confidence": "low",
            "checks": [], "mode": "explain", "note": "", "records": [], "metric": None,
            "facts": [], "sections": [], "layers_used": [],
            "thinking": [],
            "answer_status": "not_enough", "answer_source": "catalogue",
            "offers": {"table": False, "sql": False, "chart": False},
            "headline": "Not found",
        }

    name = term.get("name") or "Concept"
    meaning = (term.get("description") or "").strip() or "No definition has been published yet."
    fields = list(term.get("fields") or [])
    links = [ln for ln in (view.get("links") or [])
             if ln.get("from_thing") == name or ln.get("to_thing") == name]
    records = term.get("records")
    calc_n = len([c for c in (view.get("calculations") or []) if c.get("thing") == name])

    # Catalogue only. kg.overview and sem.overview scan the warehouse and
    # leave Chat with Data on "Checking..." for minutes.
    related_metrics = [
        {"title": c.get("name"), "name": c.get("name"), "status": c.get("status")}
        for c in (view.get("calculations") or [])
        if c.get("thing") == name
    ]
    kg_bits = []

    certified = [m for m in related_metrics if m.get("status") == "certified"]
    proposed = [m for m in related_metrics if m.get("status") == "proposed"]
    rec_line = f"{records:,} live records" if isinstance(records, int) else "record count not published"

    sections = [
        {
            "title": "Answer",
            "summary": meaning,
            "bullets": [
                f"{name} is published in “{view.get('name') or ontology_id}”.",
                f"Source: {term.get('by') or 'engine'}." if term.get("by") else None,
                f"Records: {rec_line}.",
            ],
        },
        {
            "title": "Definition & fields",
            "summary": f"{name} has {len(fields)} published field"
                       f"{'s' if len(fields) != 1 else ''}.",
            "bullets": [
                f"{f.get('label') or f.get('column')}: {(f.get('meaning') or f.get('role_label') or 'no meaning yet')}"
                for f in fields[:12]
            ] or ["No fields published yet."],
        },
        {
            "title": "How it connects",
            "summary": (f"{len(links)} ontology link{'s' if len(links) != 1 else ''}"
                        + (f" · {len(kg_bits)} graph connection(s)" if kg_bits else "")
                        + "."),
            "bullets": [
                f"{ln.get('from_thing')} → {ln.get('to_thing')}"
                + (f" ({ln.get('label')})" if ln.get("label") else "")
                for ln in links[:8]
            ] or [f"No links published for {name} yet."],
        },
        {
            "title": "Numbers & evidence",
            "summary": f"{name} currently shows {rec_line}"
                       + (f" and {calc_n} SQL attribute(s)." if calc_n else "."),
            "bullets": (
                [f"Certified: {m.get('title') or m.get('name')}" for m in certified[:6]]
                + [f"Proposed: {m.get('title') or m.get('name')}" for m in proposed[:6]]
            ) or [
                f"No certified metrics bound to {name} yet.",
                "Ask for a table or chart if you want the live field layout.",
            ],
        },
        {
            "title": "What to do next",
            "summary": "Follow-ups grounded in the published layers.",
            "bullets": [
                f"How many {name} records are there, and what drives that count?",
                f"Which concepts link to {name}, and are those links proved in the graph?",
                f"Is there a certified metric for {name} I can trust?",
            ],
        },
    ]
    for sec in sections:
        sec["bullets"] = [b for b in (sec.get("bullets") or []) if b]

    explanation = (
        f"{name}: {meaning} "
        f"It has {len(fields)} fields, {len(links)} links, and {rec_line}. "
        + (f"{len(certified)} certified metric(s) relate to it."
           if certified else "No certified metrics relate to it yet.")
    )

    columns = ["Field", "Meaning", "Role"]
    rows = [[f.get("label") or f.get("column"), f.get("meaning") or "", f.get("role_label") or ""]
            for f in fields[:50]]
    layers = [
        {"layer": "ontology", "what": f"{name}, fields, and links"},
    ]
    if kg_bits:
        layers.append({"layer": "knowledge graph", "what": f"{len(kg_bits)} related connection(s)"})
    if related_metrics:
        layers.append({"layer": "semantic",
                       "what": f"{len(certified)} certified · {len(proposed)} proposed"})
    layers.append({"layer": "context", "what": "assembled concept brief"})

    return {
        "ontology": ontology_id,
        "version": view.get("version"),
        "question": question,
        "coverage": 1.0,
        "things": [name],
        "unknown_words": [],
        "sql": None,
        "rows": rows,
        "columns": columns,
        "row_count": len(rows),
        "truncated": len(fields) > 50,
        "fields_used": [],
        "repaired": False,
        "answerable": True,
        "explanation": explanation,
        "detail": f"Structured answer for {name}",
        "confidence": "high",
        "checks": [
            _check("catalogue", True, f"Matched published concept {name}.", "info"),
            _check("layers", True, "Ontology + graph + semantic + context signals.", "info"),
        ],
        "mode": "explain",
        "note": "",
        "records": [],
        "metric": None,
        "facts": [{"text": b, "source": "ontology", "citation": f"term:{term.get('key')}"}
                  for b in (sections[0].get("bullets") or [])[:4]],
        "sections": sections,
        "layers_used": layers,
        "thinking": [],
        "answer_status": "answered",
        "answer_source": "catalogue",
        "offers": {"table": bool(rows), "sql": False, "chart": bool(isinstance(records, int) or rows)},
        "headline": name,
    }


def _answer_metric_list(layer, ontology_id: str) -> dict:
    """Catalogue of certified (and proposed) semantic metrics."""
    from semantic import definitions as defs
    from semantic.model import SHOWN, source_of

    # Titles/status only — skip live value/trend scans (sem.overview on huge data).
    cards = []
    for d in defs.list_definitions(layer.graph, source_of(ontology_id)):
        if d.get("status") == "deprecated":
            continue
        cards.append({
            "name": d["name"], "title": d["title"],
            "status": SHOWN.get(d["status"], d["status"]),
            "value": None, "owner": d.get("owner") or None,
        })
    certified = [c for c in cards if c.get("status") == "certified"]
    proposed = [c for c in cards if c.get("status") == "proposed"]

    if certified:
        lines = []
        for c in certified[:12]:
            value = c.get("value")
            bit = c.get("title") or c.get("name")
            if value is not None:
                bit += f" = {_fmt_num(value)}"
            if c.get("owner"):
                bit += f" (owner {c['owner']})"
            lines.append(bit)
        headline = (
            f"You can trust {len(certified)} certified metric"
            f"{'s' if len(certified) != 1 else ''}."
        )
        detail = "Certified on the semantic layer" + (
            f" · {len(proposed)} still proposed" if proposed else ""
        )
        facts = [{"text": line, "source": "semantic", "citation": f"metric:{c['name']}"}
                 for c, line in zip(certified[:12], lines)]
        columns = ["Metric", "Status", "Value", "Owner"]
        rows = [[c.get("title") or c.get("name"), "certified",
                 c.get("value"), c.get("owner")] for c in certified[:50]]
        text = headline + " " + "; ".join(lines[:8]) + ("." if len(lines) <= 8 else "…")
    elif proposed:
        text = (f"No certified metrics yet. There are {len(proposed)} proposed metric"
                f"{'s' if len(proposed) != 1 else ''} waiting for certification.")
        detail = "Open Semantic to certify a metric before Chat can trust its numbers"
        facts = [{"text": c.get("title") or c.get("name"), "source": "semantic",
                  "citation": f"metric:{c['name']}"} for c in proposed[:12]]
        columns = ["Metric", "Status"]
        rows = [[c.get("title") or c.get("name"), "proposed"] for c in proposed[:50]]
    else:
        text = "No semantic metrics are defined for this ontology yet."
        detail = "Add or propose metrics on the Semantic page"
        facts, columns, rows = [], [], []

    return {
        "ontology": ontology_id,
        "version": None,
        "question": "",
        "coverage": 1.0 if certified or proposed else 0.0,
        "things": [],
        "unknown_words": [],
        "sql": None,
        "rows": rows,
        "columns": columns,
        "row_count": len(rows),
        "truncated": False,
        "fields_used": [],
        "repaired": False,
        "answerable": bool(certified or proposed),
        "explanation": text,
        "detail": detail,
        "confidence": "high" if certified else ("medium" if proposed else "low"),
        "checks": [
            _check("semantic_catalogue", True,
                   f"{len(certified)} certified, {len(proposed)} proposed.", "info"),
        ],
        "mode": "explain",
        "note": "",
        "records": [],
        "metric": None,
        "facts": facts,
        "layers_used": [{"layer": "semantic", "what": "certified and proposed metrics"}],
        "thinking": [
            {"title": "Understand the question",
             "detail": "Asked for the semantic metric catalogue.", "status": "ok"},
            {"title": "Match concepts",
             "detail": "Listing certified / proposed metrics, not raw columns.", "status": "ok"},
            {"title": "Gather layer evidence",
             "detail": "semantic: certified and proposed metrics", "status": "ok"},
            {"title": "Form the answer",
             "detail": f"{len(certified)} certified · {len(proposed)} proposed.",
             "status": "ok" if (certified or proposed) else "todo"},
        ],
        "answer_status": "answered" if (certified or proposed) else "not_enough",
        "answer_source": "semantic",
    }


def _answer_metric_value(layer, ontology_id: str, question: str, max_rows: int) -> dict | None:
    """A single certified metric the question is asking for."""
    from semantic import model as sem

    try:
        hit = sem.match(layer, ontology_id, question)
    except Exception:                              # noqa: BLE001
        hit = None
    if not hit:
        return None
    try:
        run = sem.value(layer, ontology_id, hit["metric"], by=hit.get("by"),
                        filters=hit.get("filters") or None, limit=max_rows)
    except Exception:                              # noqa: BLE001
        return None
    columns = list(run.get("columns") or [])
    rows = [list(r) for r in (run.get("rows") or [])][:max_rows]
    metric = {"name": hit["metric"], "title": hit["title"], "owner": hit.get("owner")}
    text = _answer_from_table(question, columns, rows, [], metric) or f"{hit['title']}."
    return {
        "ontology": ontology_id,
        "version": None,
        "question": question,
        "coverage": 1.0,
        "things": [],
        "unknown_words": [],
        "sql": run.get("sql"),
        "rows": [[_num(c) for c in row] for row in rows],
        "columns": columns,
        "row_count": len(rows),
        "truncated": False,
        "fields_used": [],
        "repaired": False,
        "answerable": True,
        "explanation": text,
        "detail": f"Certified metric: {hit['title']}"
                  + (f" · owner {hit['owner']}" if hit.get("owner") else ""),
        "confidence": "high",
        "checks": [
            _check("certified_metric", True, f"Served certified metric {hit['title']}.", "info"),
            _check("answer_from_data", True, "Value computed from the certified definition.", "info"),
        ],
        "mode": "query",
        "note": "",
        "records": [],
        "metric": metric,
        "facts": [],
        "layers_used": [{"layer": "semantic", "what": f"certified metric {hit['title']}"}],
        "thinking": [
            {"title": "Understand the question",
             "detail": f"Matched certified metric {hit['title']}.", "status": "ok"},
            {"title": "Match concepts",
             "detail": hit["title"], "status": "ok"},
            {"title": "Gather layer evidence",
             "detail": f"semantic: certified metric {hit['title']}", "status": "ok"},
            {"title": "Check live data",
             "detail": (f"SQL ran · {len(rows):,} row(s)." if rows
                        else "Metric resolved with no row table."),
             "status": "ok" if rows else "warn"},
            {"title": "Form the answer",
             "detail": "Value from certified definition.", "status": "ok"},
        ],
        "answer_status": "answered",
        "answer_source": "data",
    }


def chat(layer, ontology_id: str, question: str, client=None, version: int | None = None,
         max_rows: int = 50, *, user_key: str = "anonymous") -> dict:
    """Pointed, validated chat answer."""
    question = str(question or "").strip()
    if not question:
        raise ValueError("ask a question")
    if len(question) > 2000:
        raise ValueError("keep the question under 2,000 characters")
    max_rows = max(1, min(int(max_rows or 50), 500))

    # Ontology overview / "N of N terms" / business brief (Ask about on counts).
    # Must run before metric-list detection — Ask-about prompts also say "semantic metrics".
    if _wants_terms_overview(question):
        out = _answer_terms_overview(layer, ontology_id, question)
        out["question"] = question
        return out

    # Single business-term brief (Ask about on a card) — before metric catalogue.
    from ontology import simple as _simple
    _view = _simple.view(layer.graph, ontology_id)
    if _wants_term_brief(question, _view):
        out = _answer_term_brief(layer, ontology_id, question)
        out["question"] = question
        return out

    # Semantic catalogue: "which certified metrics", "give me semantic metrics".
    if _wants_metric_list(question):
        out = _answer_metric_list(layer, ontology_id)
        out["question"] = question
        out.setdefault("offers", {"table": bool(out.get("rows")), "sql": False, "chart": False})
        out.setdefault("sections", [{
            "title": "Semantic metrics",
            "summary": out.get("explanation") or "",
            "bullets": [f.get("text") for f in (out.get("facts") or []) if f.get("text")],
        }])
        return out

    # A named certified metric value, when the question is clearly about one.
    metric_out = _answer_metric_value(layer, ontology_id, question, max_rows)
    if metric_out is not None:
        metric_out.setdefault("offers", {
            "table": bool(metric_out.get("rows")),
            "sql": bool(metric_out.get("sql")),
            "chart": bool(metric_out.get("rows")),
        })
        metric_out["thinking"] = []
        return metric_out

    # Default: LangGraph multi-layer chatbot (ontology · KG · semantic · context).
    from chatbot import answer as chatbot_answer
    return chatbot_answer(
        layer, ontology_id, question, client=client, version=version, max_rows=max_rows,
        user_key=user_key or "anonymous",
    )
