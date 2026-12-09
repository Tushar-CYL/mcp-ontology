"""Four layer agents gather. One presenter decides what the chat shows.

Numbers in the presenter's sentence come only from SQL rows or the catalogue.
"""

from __future__ import annotations

import re

from backend.app.mcp import context as scope
from backend.app.mcp.servers import call_tool
from backend.app.sql.compiler import compile_sql
from backend.app.sql.executor import run_sql

_STOP = {
    "tell", "about", "many", "there", "what", "this", "with", "from", "have",
    "does", "report", "weekly", "brief", "review", "show", "give", "need",
    "that", "your", "data", "records", "record", "count", "total", "into",
    "concepts", "concept", "terms", "term", "cover", "covers", "covered",
    "explain", "detail", "definition", "should", "next", "fields", "links",
}

_DIM = {
    "formula_count": "status",
    "batch_count": "disposition",
    "quality_check_count": "result",
    "trial_count": "outcome",
}


# When a single-total metric is asked to be charted, break it down by this dim.
_CHART_DIM = {
    "total_target_value": "spec_type", "average_target_value": "spec_type",
    "average_spec_min": "spec_type", "average_spec_max": "spec_type",
    "total_measured_value": "check_type", "average_measured_value": "check_type",
}


def _wants_chart(question: str) -> bool:
    q = f" {(question or '').lower()} "
    return any(w in q for w in (" chart", " visuali", " plot", " graph", " bar ", " breakdown"))


def _dim_for(metric_id: str | None) -> str | None:
    """The groupable dimension for a metric. Auto-built sources store it on the
    metric; CPG falls back to subject matching."""
    if metric_id:
        from backend.app.mcp.semantic_tools import metric_dimension
        stored = metric_dimension(metric_id)
        if stored:
            return stored
    mid = metric_id or ""
    if "formula" in mid and "ingredient" not in mid:
        return "status"
    if "batch" in mid:
        return "disposition"
    if "trial" in mid and "result" not in mid:
        return "outcome"
    if "quality" in mid:
        return "result"
    return None


_FROM = re.compile(r'\bFROM\s+("?[\w]+"?)\."?([\w]+)"?', re.IGNORECASE)


def _metric_columns(metric_id: str) -> list[str]:
    """The columns of the table a metric is computed from (current dataset)."""
    from backend.app.mcp.semantic_tools import _base_sql
    m = _FROM.search(_base_sql(metric_id) or "")
    if not m:
        return []
    schema, table = m.group(1).strip('"'), m.group(2)
    try:
        from backend.app.db.engine import connect
        with connect() as con:
            return [r["column_name"] for r in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s", [schema, table]).fetchall()]
    except Exception:  # noqa: BLE001
        return []


def _question_dim(metric_id: str | None, question: str) -> str | None:
    """A field of the metric's own table that the question names.

    "how many adverse events are serious" / "... by event term" -> serious /
    event_term. Data-driven: any column of that table counts (ids excluded),
    the longest name mentioned wins."""
    if not metric_id:
        return None
    from backend.app.mcp.semantic_tools import _base_sql
    measured_expr = (_base_sql(metric_id) or "").lower().split(" from ")[0]
    q = " " + re.sub(r"[^a-z0-9]+", " ", (question or "").lower()) + " "
    best = None
    for col in _metric_columns(metric_id):
        low = col.lower()
        if low.endswith("_id") or low in ("id", "__row"):
            continue
        if low in measured_expr:
            continue          # the column being measured is never its own breakdown
        words = re.sub(r"[^a-z0-9]+", " ", low).strip()
        if words and f" {words} " in q and (best is None or len(words) > len(best[1])):
            best = (col, words)
    return best[0] if best else None


def _call(layer, ontology_id: str, server: str, name: str, arguments: dict) -> dict:
    tokens = scope.bind(layer, ontology_id)
    try:
        return call_tool(server, name, arguments)
    finally:
        scope.reset(tokens)


def ontology_agent(layer, ontology_id: str, question: str, intent: str = "metric_lookup") -> dict:
    if intent == "catalogue":
        listed = _call(layer, ontology_id, "ontology", "list_concepts", {"limit": 40}).get("data") or {}
        concepts = listed.get("concepts") or []
        count = int(listed.get("count") or len(concepts))
        names = [c.get("label") for c in concepts if c.get("label")]
        finding = (
            f"{listed.get('ontology') or ontology_id} publishes {count} concept"
            f"{'s' if count != 1 else ''}."
            + ((" " + ", ".join(names[:8]) + ".") if names else "")
        )
        return {
            "agent": "Ontology",
            "finding": finding,
            "data": {
                "label": None,
                "catalogue": True,
                "ontology": listed.get("ontology") or ontology_id,
                "count": count,
                "concepts": concepts,
                "link_count": listed.get("link_count") or 0,
                "truncated": bool(listed.get("truncated")),
            },
        }

    data = (_call(layer, ontology_id, "ontology", "resolve_question", {"question": question}).get("data") or {})
    if not data.get("label"):
        # Fall back to quoted phrases, then single words. Prefer the longest name.
        hits = []
        quoted = re.findall(r'["“”\']([^"“”\']{2,80})["“”\']', question or "")
        terms = quoted + [word for word in re.findall(r"[a-z]{4,}", (question or "").lower()) if word not in _STOP]
        for term in terms:
            hit = (_call(layer, ontology_id, "ontology", "resolve_concept", {"term": term}).get("data") or {})
            if hit.get("label"):
                hits.append(hit)
        hits.sort(key=lambda h: (0 if str(h.get("label") or "").lower() in (question or "").lower() else 1,
                                 -len(str(h.get("label") or "").split())))
        data = hits[0] if hits else {}

    label = data.get("label")
    records = data.get("records")
    fields = data.get("fields")
    if label and records is not None and fields is not None:
        finding = (
            f"{label} is a published concept with {int(fields)} fields, "
            f"{len(data.get('links') or [])} links, and {int(records):,} records."
        )
    elif label and records is not None:
        finding = f"{label} is a published concept with {int(records):,} records."
    elif label:
        finding = f"{label} is the published concept for this question."
    else:
        finding = "No published concept matches this question yet."
    return {"agent": "Ontology", "finding": finding, "data": data}


def knowledge_graph_agent(layer, ontology_id: str, question: str, label: str | None,
                          *, catalogue: dict | None = None, links: list | None = None) -> dict:
    if catalogue:
        names = [c.get("label") for c in (catalogue.get("concepts") or []) if c.get("label")]
        link_count = int(catalogue.get("link_count") or 0)
        sample = ", ".join(names[:5]) if names else "published concepts"
        finding = (
            f"The knowledge graph connects {sample}"
            + (f" across {link_count} ontology links." if link_count else ".")
        )
        return {
            "agent": "Knowledge graph",
            "finding": finding,
            "data": {"sources": names[:10], "link_count": link_count, "links": []},
        }
    if label and links:
        bits = []
        for ln in links[:6]:
            other = ln.get("to") if ln.get("from") == label else ln.get("from")
            if other:
                bits.append(other)
        finding = (
            f"{label} connects to {', '.join(bits)}."
            if bits else f"{label} is on the knowledge graph."
        )
        return {
            "agent": "Knowledge graph",
            "finding": finding,
            "data": {"sources": bits, "links": links},
        }
    query = label or question
    data = (_call(layer, ontology_id, "kg", "graph_rag_search", {"query": query, "k": 5}).get("data") or {})
    sources = [s for s in (data.get("sources") or []) if s][:4]
    if label and len(sources) > 1:
        others = [s for s in sources if s != label][:3]
        finding = f"{label} connects to {', '.join(others)}." if others else f"{label} is on the knowledge graph."
    elif sources:
        finding = "Related concepts: " + ", ".join(sources[:3]) + "."
    else:
        finding = "No knowledge-graph links for this question."
    return {"agent": "Knowledge graph", "finding": finding, "data": {**data, "links": links or []}}


def semantic_agent(layer, ontology_id: str, question: str, label: str | None, intent: str, entitlements: dict) -> dict:
    if intent in ("catalogue", "context_walk"):
        return {
            "agent": "Semantic",
            "finding": "No metric SQL is required for this question.",
            "data": {"metric_id": None, "rows": [], "sql_hash": None, "grouped": False},
        }
    card = (_call(layer, ontology_id, "semantic", "find_metric", {"question": question}).get("data") or {}).get("metric")
    # Certify / unlock / "is it certified" questions want the metric card, not a value.
    if card and _about_metric(question):
        status = card.get("status") or "proposed"
        finding = f"{card.get('title')} is {status}."
        return {
            "agent": "Semantic",
            "finding": finding,
            "data": {"metric_id": card.get("name"), "rows": [], "sql_hash": None, "grouped": False, "card": card},
        }
    # Resolve a metric to run: the exact metric the question named wins over a
    # keyword guess ("rejected production batches" must not become product_count).
    metric_id = (card.get("name") if card else None) or _metric(question, label)
    # Everything below reads this dataset's metrics: bind it, or the lookups
    # fall back to the default dataset and the breakdown is lost.
    _tokens = scope.bind(layer, ontology_id)
    try:
        return _semantic_run(question, intent, entitlements, card, metric_id)
    finally:
        scope.reset(_tokens)


def _semantic_run(question, intent, entitlements, card, metric_id) -> dict:
    rows: list[dict] = []
    sql_hash = None
    sql_text = None
    grouped = False
    named = _question_dim(metric_id, question)
    dim = named or _dim_for(metric_id)
    use_dim = None
    # Run for value/trend/report intents, and for an 'explain' that named a metric
    # (e.g. "what is the total target value" wants the number, not a brief).
    runnable = intent in ("metric_lookup", "trend", "comparison", "why", "report") or (
        intent == "explain" and bool(card))
    if metric_id and runnable:
        wants_by = bool(dim) and f" by {dim.replace('_', ' ')}" in f" {question.lower().replace('_', ' ')}"
        # A field the question names is always a breakdown ("how many are
        # serious" -> split by serious); otherwise the metric's own dimension
        # for why/compare/trend/report questions.
        use_dim = dim if (named or intent in ("why", "comparison", "trend", "report") or wants_by) else None
        # "make a chart of this" on a single total: break it down so there is
        # something to plot (by the metric's own dimension).
        if use_dim is None and _wants_chart(question):
            use_dim = _CHART_DIM.get(metric_id) or _dim_for(metric_id)
        compiled = compile_sql(
            metric_id,
            dimensions=[use_dim] if use_dim else None,
            grain=use_dim,
            entitlements=entitlements,
        )
        if not compiled.get("ok"):
            compiled = compile_sql(metric_id, entitlements=entitlements)
        if compiled.get("ok"):
            executed = run_sql(compiled["data"]["sql"])
            if not executed.get("ok") and use_dim:
                compiled = compile_sql(metric_id, entitlements=entitlements)
                executed = run_sql(compiled["data"]["sql"]) if compiled.get("ok") else executed
            if executed.get("ok"):
                rows = executed["rows"]
                sql_hash = executed["sql_hash"]
                sql_text = compiled["data"]["sql"]
                grouped = any("dim" in row for row in rows)
    title = (card or {}).get("title") or _metric_title(metric_id) or (metric_id or "the metric")
    if rows and not grouped:
        finding = f"{title}: {_fmt(rows[0].get('value'))}."
    elif rows:
        finding = "Measured split is ready for a chart or a report."
    elif card:
        finding = f"{card.get('title')} is {card.get('status') or 'proposed'}."
    elif metric_id:
        finding = "A metric was found, but the query returned no rows."
    else:
        finding = "No governed metric matches this question, so no SQL was run."
    return {
        "agent": "Semantic",
        "finding": finding,
        "data": {"metric_id": metric_id, "rows": rows, "sql_hash": sql_hash,
                 "sql": sql_text, "grouped": grouped, "title": title if rows else None,
                 "dimension": use_dim if (rows and grouped) else None,
                 "card": card if (not rows and card) else None},
    }


def _metric_title(metric_id: str | None) -> str | None:
    """The published title of a metric id, for a clean answer sentence."""
    if not metric_id:
        return None
    try:
        from backend.app.db.engine import connect
        with connect(readonly=True) as con:
            row = con.execute(
                "SELECT title FROM semantic.metric_definition WHERE name = %s", [metric_id]
            ).fetchone()
        return (row or {}).get("title")
    except Exception:  # noqa: BLE001
        return None


def _fmt(value) -> str:
    """A measured value as a business number (thousands separators)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:,.0f}" if number == int(number) else f"{number:,.2f}"


def _about_metric(question: str) -> bool:
    q = f" {(question or '').lower()} "
    return any(w in q for w in (
        " certify ", " certified ", " proposed ", " unlock ", " calculated ",
        " metric ", " metrics ", " kpi ",
    ))


def context_agent(layer, ontology_id: str, user_id: str, role: str,
                  question: str = "", intent: str = "metric_lookup") -> dict:
    data = (_call(layer, ontology_id, "context", "get_user_scope", {"user_id": user_id or role}).get("data") or {})
    who = "director" if role == "director" or data.get("role") == "director" else "manager"
    data["role"] = who
    entitlements = data.get("entitlements") or {"tenant": "default", "role": who}
    entitlements["role"] = who
    data["entitlements"] = entitlements
    finding = f"Reading as a {who}."
    if intent == "context_walk":
        pack = (_call(layer, ontology_id, "context", "ask_context", {
            "question": question, "budget_chars": 2000,
        }).get("data") or {})
        data["pack"] = pack
        things = [t for t in (pack.get("things") or []) if t][:4]
        finding = (
            f"Context pack ready for {', '.join(things)}."
            if things else "Context pack assembled from the graph."
        )
    return {"agent": "Context", "finding": finding, "data": data}


def present(intent: str, *, label: str | None, rows: list[dict], grouped: bool,
            ambiguous: bool, blueprint_id: str | None, role: str,
            catalogue: dict | None = None, ontology: dict | None = None,
            graph: dict | None = None,             context_pack: dict | None = None, metric_card: dict | None = None,
            measured: str | None = None) -> tuple[str, str, list[dict]]:
    """Return (surface, business sentence, answer sections)."""
    from backend.app.supervisor.policies import presentation_for

    if metric_card and metric_card.get("title"):
        return "explain", *_metric_pack(metric_card)

    if intent == "catalogue" and catalogue:
        return "table", _catalogue_phrase(catalogue, role), []

    if intent == "context_walk" and context_pack:
        lead = (context_pack.get("explanation") or "").strip() or "Context pack is ready."
        if context_pack.get("detail") and context_pack.get("status") != "answered":
            # Keep the short lead; detail stays in the bubble note via sections.
            pass
        return "explain", lead, list(context_pack.get("sections") or [])

    if intent == "explain" and ontology and ontology.get("label"):
        return "explain", *_explain_pack(ontology, graph or {}, role)

    surface = presentation_for(
        intent, row_count=len(rows), grouped=grouped,
        ambiguous=ambiguous and not rows, blueprint_id=blueprint_id,
    )
    name = label or "This"
    if measured and rows:
        # A measured answer is named after what was measured ("Number of
        # Batch records" -> Batch), not the concept the wording matched.
        subject = re.sub(r"^(number of|total|average)\s+", "", measured.strip(), flags=re.I)
        name = re.sub(r"\s+records?$", "", subject, flags=re.I).strip() or name
    if surface == "refuse":
        return surface, "That is outside Chat with Data. Ask about a published concept, a count, or a report.", []
    if surface == "clarify":
        return surface, "I could not match that to a published concept or a semantic metric.", []
    if surface == "kpi" and rows:
        value = int(rows[0].get("value") or 0)
        text = (
            f"{name}: {value:,}. That is the measured count in the published data."
            if role == "director" else f"{name} has {value:,} records."
        )
        return surface, text, []
    if rows and grouped:
        bits = [f"{row.get('dim')}: {int(row.get('value') or 0):,}" for row in rows[:6]]
        lead = "Decision split" if role == "director" else "Working split"
        return surface, f"{lead} for {name}. " + "; ".join(bits) + ".", []
    if rows:
        return surface, f"{name}: {int(rows[0].get('value') or 0):,}.", []
    if label:
        return surface, f"{label} is in the ontology. There is no measured figure for this wording yet.", []
    return surface, "Nothing measured matched that question.", []


def _explain_pack(ontology: dict, graph: dict, role: str) -> tuple[str, list[dict]]:
    name = ontology.get("label") or "Concept"
    meaning = (ontology.get("description") or "").strip() or "No definition has been published yet."
    fields = ontology.get("field_rows") or []
    links = ontology.get("links") or graph.get("links") or []
    records = ontology.get("records")
    rec_line = f"{int(records):,} records" if isinstance(records, int) else "records unknown"
    lead = (
        f"{name}: {meaning} It has {len(fields)} fields, {len(links)} links, and {rec_line}."
    )
    if role == "director":
        lead = f"Decision brief. {lead}"

    neighbors = []
    for ln in links[:8]:
        other = ln.get("to") if ln.get("from") == name else ln.get("from")
        if other:
            bit = f"{ln.get('from')} → {ln.get('to')}"
            if ln.get("label"):
                bit += f" ({ln.get('label')})"
            neighbors.append(bit)

    sections = [
        {
            "title": "Direct answer",
            "summary": meaning,
            "bullets": [
                f"{name} is a published concept.",
                f"Records: {rec_line}.",
            ],
        },
        {
            "title": "Definition & fields",
            "summary": f"{name} has {len(fields)} published field{'s' if len(fields) != 1 else ''}.",
            "bullets": [
                f"{f.get('name')}: {f.get('meaning') or 'no meaning yet'}"
                for f in fields[:12]
            ] or ["No fields published yet."],
        },
        {
            "title": "How it connects",
            "summary": f"{len(links)} published link{'s' if len(links) != 1 else ''}.",
            "bullets": neighbors or [f"No links published for {name} yet."],
        },
        {
            "title": "Numbers & evidence",
            "summary": f"{name} currently shows {rec_line}.",
            "bullets": [
                f"Fields published: {len(fields)}.",
                f"Links published: {len(links)}.",
            ],
        },
        {
            "title": "What to do next",
            "summary": "Follow-ups grounded in the published layers.",
            "bullets": [
                f"How many {name} records are there?",
                f"Which concepts link to {name}?",
                f"Is there a certified metric for {name}?",
            ],
        },
    ]
    return lead, sections


def _metric_pack(card: dict) -> tuple[str, list[dict]]:
    title = card.get("title") or "This metric"
    status = (card.get("status") or "proposed").lower()
    desc = (card.get("description") or "").strip() or "No definition has been published yet."
    formula = (card.get("formula") or "").strip()
    owner = (card.get("owner") or "").strip()
    unit = (card.get("unit") or "").strip()
    if status == "certified":
        lead = (
            f"{title} is already certified. Chat and reports can use it as a trusted number."
        )
        unlock = "It is already available as a governed metric."
    else:
        lead = (
            f"{title} is {status}. Certify it when the formula and the owner are right. "
            "Certifying unlocks it as a trusted number in Chat and in reports."
        )
        unlock = (
            "After certification, Chat can answer with this metric and reports can cite it. "
            f"Until then it stays {status}."
        )
    sections = [
        {
            "title": "Direct answer",
            "summary": lead,
            "bullets": [desc],
        },
        {
            "title": "Definition & fields",
            "summary": f"Status: {status}.",
            "bullets": [
                f"Formula: {formula}" if formula else "No formula published yet.",
                f"Unit: {unit}" if unit else None,
                f"Owner: {owner}" if owner else "No owner published yet.",
            ],
        },
        {
            "title": "What it unlocks",
            "summary": unlock,
            "bullets": [
                "Trusted answers in Chat with Data.",
                "The metric can be cited in a report.",
                "It leaves the proposed list on Semantic.",
            ] if status != "certified" else [
                "Already trusted in Chat with Data.",
                "Already available for reports.",
            ],
        },
        {
            "title": "What to do next",
            "summary": "Decide on the Semantic page.",
            "bullets": [
                f"Open {title} on Semantic and certify it." if status != "certified"
                else f"Ask how {title} is calculated.",
                f"What does {title} measure?",
            ],
        },
    ]
    for sec in sections:
        sec["bullets"] = [b for b in (sec.get("bullets") or []) if b]
    return lead, sections


def _catalogue_phrase(catalogue: dict, role: str) -> str:
    concepts = catalogue.get("concepts") or []
    count = int(catalogue.get("count") or len(concepts))
    name = catalogue.get("ontology") or "This ontology"
    lead = (
        f"Decision brief. {name} publishes {count} concept{'s' if count != 1 else ''}."
        if role == "director"
        else f"{name} covers {count} published concept{'s' if count != 1 else ''}."
    )
    bits = []
    for item in concepts[:12]:
        label = item.get("label")
        if not label:
            continue
        meaning = (item.get("description") or "").strip()
        records = item.get("records")
        rec = f"{int(records):,} records" if isinstance(records, int) else "records unknown"
        fields = int(item.get("fields") or 0)
        links = int(item.get("links") or 0)
        if meaning:
            bits.append(f"{label}: {meaning[:90]} · {fields} fields · {links} links · {rec}")
        else:
            bits.append(f"{label}: {fields} fields · {links} links · {rec}")
    body = " ".join(bits)
    more = f" Plus {count - len(bits)} more." if count > len(bits) else ""
    return f"{lead} {body}{more}".strip()


def _metric(question: str, label: str | None) -> str | None:
    q = (question or "").lower()
    if "formula ingredient" in q or ("ingredient" in q and "formula" in q):
        return "formula_ingredient_count"
    if label:
        key = label.lower().replace(" ", "_")
        if "formula" in key and "ingredient" in key:
            return "formula_ingredient_count"
        if "order" in key:
            return "production_order_count"
        if "formula" in key:
            return "formula_count"
        if "batch" in key:
            return "batch_count"
        if "trial" in key:
            return "trial_count"
        if "quality" in key:
            return "quality_check_count"
        if "product" in key and "formula" not in key:
            return "product_count"
        if "brand" in key:
            return "brand_count"
        if key == "ingredient" or key.endswith("_ingredient") and "formula" not in key:
            return "ingredient_count"
    for word, metric in (
        ("batch", "batch_count"),
        ("trial", "trial_count"),
        ("quality", "quality_check_count"),
        ("order", "production_order_count"),
        ("product", "product_count"),
        ("formula", "formula_count"),
        ("brand", "brand_count"),
        ("ingredient", "ingredient_count"),
    ):
        if word in q:
            return metric
    return None
