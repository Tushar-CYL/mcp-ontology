"""Your data at a glance: the first thing the Context page shows.

Before anyone types a question, show what the data holds, as a few charts
chosen from the ontology's own fields. Each chart carries the question that
asks about it, so a person can click instead of type.

Everything here is plain SQL over the ontology's tables; no AI is involved.

On industry-scale sources (100M+ rows), KPIs use row counts only and charts
are built from capped samples so the page never hangs past the client timeout.
"""

from __future__ import annotations

from knowledge_graph import explore as kg
from knowledge_graph.build import qi
from ontology import scale, simple

MAX_CHARTS = 6
TOP = 10
CATEGORY_MAX = 25


def _distinct_sample(g, ref: str, col: str, rows: int) -> int:
    if scale.is_huge(rows):
        return int(g.sql(
            f"SELECT approx_count_distinct({qi(col)}) FROM "
            f"{scale.sample_ref(ref, col)}")[0][0] or 0)
    return int(g.sql(f"SELECT approx_count_distinct({qi(col)}) FROM {ref}")[0][0] or 0)


def _is_text(f) -> bool:
    return "VARCHAR" in str(f.get("type") or "").upper() or "TEXT" in str(f.get("type") or "").upper()


def _is_time(f) -> bool:
    t = str(f.get("type") or "").upper()
    return f.get("role") == "date" and ("DATE" in t or "TIME" in t)


def _num(v):
    if isinstance(v, float):
        return round(v, 2)
    return v


def insights(layer, ontology_id: str) -> dict:
    from ontology import cache
    return cache.remember(layer.graph, "ctx.insights", ontology_id, (),
                          lambda: _insights(layer, ontology_id),
                          ttl=scale.INSIGHTS_TTL_S)


def _insights(layer, ontology_id: str) -> dict:
    view = simple.view(layer.graph, ontology_id)
    m = kg.model(layer, ontology_id)
    g = layer.graph
    kpis, charts = [], []
    sampled = False

    rows_of = scale.row_counts(g, m["sets"])
    degree: dict = {}
    for link in m["links"]:
        for end in (link["child"], link["parent"]):
            degree[end] = degree.get(end, 0) + 1
    # The most connected things first (orders, customers), not the biggest
    # table: a million-row lookup table that links to nothing says little.
    sets = sorted(m["sets"].values(), key=lambda s: (-degree.get(s["member"], 0), -rows_of[s["member"]]))
    for s in sets[:4]:
        kpis.append({"label": f"{s['thing']} records", "value": rows_of[s["member"]],
                     "question": f"How many {s['thing']} records are there?"})

    # Money totals — full SUM only on smaller tables; huge sources skip (open Ask).
    for s in sets:
        n = rows_of[s["member"]]
        for f in s["fields"]:
            if f.get("role") == "amount" and f.get("check") == "verified" and len(kpis) < 6:
                if scale.is_huge(n):
                    sampled = True
                    continue
                total = g.sql(f"SELECT sum(TRY_CAST({qi(f['column'])} AS DOUBLE)) FROM {s['ref']}")[0][0]
                if total is not None:
                    kpis.append({"label": f"Total {f['label']}", "value": _num(float(total)),
                                 "unit": f.get("unit"),
                                 "question": f"What is the total {f['label']}?"})

    # Over time: last months only; on huge tables scan a recent sample window.
    for s in sets:
        date = next((f for f in s["fields"] if _is_time(f)), None)
        if not date:
            continue
        n = rows_of[s["member"]]
        dc = qi(date["column"])
        if scale.is_huge(n):
            sampled = True
            src = (f"(SELECT {dc} AS d FROM {s['ref']} WHERE {dc} IS NOT NULL "
                   f"ORDER BY {dc} DESC LIMIT {scale.SAMPLE_ROWS})")
            rows = g.sql(f"""
                SELECT strftime(date_trunc('month', TRY_CAST(d AS TIMESTAMP)), '%Y-%m') AS m,
                       count(*) FROM {src}
                GROUP BY 1 HAVING m IS NOT NULL ORDER BY 1""")
        else:
            rows = g.sql(f"""
                SELECT strftime(date_trunc('month', TRY_CAST({dc} AS TIMESTAMP)), '%Y-%m') AS m,
                       count(*) FROM {s['ref']} WHERE {dc} IS NOT NULL
                GROUP BY 1 HAVING m IS NOT NULL ORDER BY 1 DESC LIMIT 24""")
            rows = list(reversed(rows))
        peak = max((int(r[1]) for r in rows), default=0)
        while len(rows) > 3 and int(rows[-1][1]) < 0.05 * peak:
            rows = rows[:-1]
        if len(rows) >= 3:
            charts.append({"id": f"time:{s['member']}", "kind": "line",
                           "title": f"{s['thing']} records per month",
                           "subtitle": f"by {date['label']}"
                                       + (" (recent sample)" if scale.is_huge(n) else ""),
                           "x": [r[0] for r in rows], "y": [int(r[1]) for r in rows],
                           "y_label": "records",
                           "question": f"How many {s['thing']} records per month?"})
            break

    # Breakdowns: sample when huge so GROUP BY never scans 100M rows.
    for s in sets:
        if len(charts) >= MAX_CHARTS:
            break
        n = rows_of[s["member"]]
        cats = [f for f in s["fields"] if _is_text(f) and not f.get("personal")
                and f.get("role") not in ("identifier", "reference", "name", "text")
                and f["column"] != s.get("label")]
        # Prefer ontology roles that already mean few values — avoid distinct scans.
        cat = next((f for f in cats if f.get("role") in ("category", "flag", "status", "enum")), None)
        if cat is None:
            cat = next((f for f in cats
                        if 2 <= _distinct_sample(g, s["ref"], f["column"], n) <= CATEGORY_MAX), None)
        if not cat:
            continue
        cc = qi(cat["column"])
        fact = (scale.sample_ref(s["ref"], None, scale.SAMPLE_ROWS)
                if scale.is_huge(n) else s["ref"])
        if scale.is_huge(n):
            sampled = True
            rows = g.sql(f"""SELECT CAST({cc} AS VARCHAR), count(*) FROM {fact} t
                            WHERE {cc} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP}""")
        else:
            rows = g.sql(f"""SELECT CAST({cc} AS VARCHAR), count(*) FROM {s['ref']}
                            WHERE {cc} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP}""")
        charts.append({"id": f"cat:{s['member']}.{cat['column']}", "kind": "bar",
                       "title": f"{s['thing']} records by {cat['label']}",
                       "subtitle": "from a sample" if scale.is_huge(n) else None,
                       "x": [str(r[0]) for r in rows], "y": [int(r[1]) for r in rows],
                       "y_label": "records",
                       "question": f"How many {s['thing']} records per {cat['label']}?"})
        money = next((f for f in s["fields"] if f.get("role") == "amount"
                      and f.get("check") == "verified"), None)
        if money and len(charts) < MAX_CHARTS and not scale.is_huge(n):
            rows = g.sql(f"""SELECT CAST({cc} AS VARCHAR),
                                    sum(TRY_CAST({qi(money['column'])} AS DOUBLE)) FROM {s['ref']}
                            WHERE {cc} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP}""")
            charts.append({"id": f"sum:{s['member']}.{money['column']}.{cat['column']}", "kind": "bar",
                           "title": f"Total {money['label']} by {cat['label']}",
                           "x": [str(r[0]) for r in rows], "y": [_num(float(r[1] or 0)) for r in rows],
                           "y_label": money.get("unit") or money["label"],
                           "question": f"What is the total {money['label']} per {cat['label']}?"})

    # Knowledge-graph sources: ONE set of charts across all of them.
    if m["graphs"]:
        sources = list(m["graphs"])
        things = sorted(((t["name"], t["records"]) for t in view["things"]
                         if any("#" in x for x in t["tables"])), key=lambda x: -x[1])
        types_chart = rel_chart = None
        if things:
            kpis.append({"label": "Entities", "value": sum(n for _, n in things),
                         "question": "How many entities are there?"})
            types_chart = {"id": "graph:types", "kind": "bar", "title": "Entities by type",
                           "x": [n for n, _ in things[:TOP]], "y": [c for _, c in things[:TOP]],
                           "y_label": "entities", "question": ""}
            charts.append(types_chart)
        rels = sorted((link for link in view["links"] if link.get("triples")),
                      key=lambda x: -x["triples"])[:TOP]
        if rels:
            kpis.append({"label": "Connections", "value": sum(int(link["triples"]) for link in view["links"]
                                                              if link.get("triples")),
                         "question": "Which relations are most common?"})
            rel_chart = {"id": "graph:rels", "kind": "bar", "title": "Most common relations",
                         "x": [link["label"] for link in rels], "y": [int(link["triples"]) for link in rels],
                         "y_label": "connections", "horizontal": True, "question": ""}
            charts.append(rel_chart)
        # Hub chart: sample triples per source so degree never scans the full graph.
        hub_parts = []
        for q in m["graphs"].values():
            sampled = True
            hub_parts.append(f"""
                SELECT coalesce(e.label, deg.id) AS name, deg.d AS d FROM (
                  SELECT x AS id, count(*) d FROM (
                    SELECT h AS x FROM ({q['triples']}) LIMIT {scale.SAMPLE_ROWS}
                    UNION ALL
                    SELECT t FROM ({q['triples']}) LIMIT {scale.SAMPLE_ROWS}
                  ) GROUP BY 1) deg
                LEFT JOIN (SELECT id, any_value(label) AS label FROM ({q['entities']})
                           GROUP BY id) e ON e.id = deg.id""")
        if hub_parts:
            hubs = g.sql(
                f"SELECT name, sum(d) FROM ({' UNION ALL '.join(hub_parts)}) "
                f"GROUP BY name ORDER BY 2 DESC, 1 LIMIT {TOP}")
            if hubs:
                names = [str(h[0]).replace("_", " ") for h in hubs]
                charts.append({"id": "graph:hubs", "kind": "bar", "title": "Most connected entities",
                               "subtitle": (f"across {len(sources)} sources (sample)"
                                            if len(sources) > 1 else "sample"),
                               "x": [str(h[0]) for h in hubs], "y": [int(h[1]) for h in hubs],
                               "y_label": "connections", "horizontal": True,
                               "question": f"What is {names[0]} connected to?"})
                verb = (rels[0].get("verb") or "use") if rels else "use"
                first, _, rest = verb.partition(" ")
                if first.endswith("s") and not first.endswith("ss"):
                    first = first[:-1]
                verb = f"{first} {rest}".strip()
                if types_chart:
                    types_chart["question"] = f"What does {names[1 % len(names)]} {verb}?"
                if rel_chart:
                    rel_chart["question"] = f"What does {names[2 % len(names)]} {verb}?"

    seen: set = set()
    charts = [c for c in charts if not (c["title"] in seen or seen.add(c["title"]))]
    seen = set()
    kpis = [k for k in kpis if not (k["label"] in seen or seen.add(k["label"]))]
    charts = charts[:MAX_CHARTS]
    questions = list(dict.fromkeys(c["question"] for c in charts if c["question"]))[:5]
    return {"ontology": {"id": view["id"], "name": view["name"]},
            "kpis": kpis[:6], "charts": charts, "questions": questions,
            "sampled": sampled}
