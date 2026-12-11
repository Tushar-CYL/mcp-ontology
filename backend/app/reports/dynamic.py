"""Dynamic report generation.

A report is built from a natural-language requirement and the **actual dataset**,
not a fixed blueprint. The engine:

* reads the available governed metrics and dimensions (semantic layer);
* picks the metrics relevant to the requirement (RAG + keywords);
* plans KPI cards, a set of **varied** charts (bar / line / donut / pie by data
  shape — never the same chart repeated), and a detail table;
* executes real, validated, read-only SQL for every number;
* writes grounded business insights and a per-section SQL appendix.

Every figure comes from executed SQL. No blueprint, no fixed layout.
"""

from __future__ import annotations

import json
import uuid

from backend.app.db.engine import connect
from backend.app.sql.compiler import compile_sql
from backend.app.sql.executor import run_sql

ENT = {"tenant": "default", "role": "manager"}
CHART_TYPES = ["bar", "line", "donut", "pie", "kpi", "treemap"]


def effective_ontology(ontology: str | None) -> str:
    """Resolve the ontology id to one that actually has governed metrics.

    The frontend passes a slug of the dataset name (e.g. ``cpg-personal-care``)
    while the metrics are stored under a canonical id (``cpg``). If the requested
    id has no metrics, fall back to the richest one so chips never come back empty.
    """
    # Never substitute another dataset's metrics: a dataset shows its own or none.
    return ontology or "cpg"


# -- what the dataset offers (for the modal) ---------------------------------- #
def requirements(ontology: str = "cpg") -> dict:
    ontology = effective_ontology(ontology)
    """Metrics and dimensions the user can build a report from."""
    with connect(readonly=True) as con:
        mets = con.execute(
            "SELECT name, title, coalesce(description,'') AS d, status, value_expr "
            "FROM semantic.metric_definition WHERE ontology_id = %s ORDER BY title", [ontology]
        ).fetchall()
    metrics = []
    for m in mets:
        metrics.append({"name": m["name"], "title": m["title"],
                        "kind": _kind(m["name"], m["value_expr"] or ""),
                        "status": m["status"], "description": m["d"]})
    return {"metrics": metrics, "dimensions": _dimensions(),
            "chart_types": CHART_TYPES,
            "detail_levels": ["executive summary", "detailed analytical report",
                              "comprehensive business report"]}


def _subject(title: str) -> str:
    stop = {"number", "of", "records", "record", "total", "average"}
    words = [w for w in (title or "").split() if w.lower() not in stop]
    return (" ".join(words).strip() or "records")


def report_suggestions(ontology: str = "cpg") -> list[dict]:
    """3–4 ready-to-run report ideas, built from this dataset (no fixed text).

    Each is a full prompt the user can click to generate, or edit. They cover
    different angles — an overview, a breakdown, a cross-analysis, key totals —
    using the dataset's own tables and dimensions."""
    ontology = effective_ontology(ontology)
    try:
        with connect() as con:
            classes = con.execute(
                "SELECT label, record_count FROM ontology.ontology_class "
                "WHERE ontology_id = %s ORDER BY record_count DESC NULLS LAST", [ontology]).fetchall()
            mets = con.execute(
                "SELECT title, dimension, dimension2 FROM semantic.metric_definition "
                "WHERE ontology_id = %s", [ontology]).fetchall()
    except Exception:  # noqa: BLE001
        classes, mets = [], []

    out: list[dict] = []
    if classes:
        names = ", ".join(c["label"] for c in classes[:3])
        out.append({"title": "Executive overview",
                    "prompt": f"Executive overview of {names} with record volumes, "
                              f"key totals and averages"})
    dimmed = [m for m in mets if m["dimension"]]
    if dimmed:
        d = dimmed[0]["dimension"].replace("_", " ")
        out.append({"title": f"{_subject(dimmed[0]['title']).title()} breakdown",
                    "prompt": f"{dimmed[0]['title']} broken down by {d}, with the leaders and laggards"})
    crossed = [m for m in mets if m["dimension"] and m["dimension2"]]
    if crossed:
        d1 = crossed[0]["dimension"].replace("_", " ")
        d2 = crossed[0]["dimension2"].replace("_", " ")
        out.append({"title": "Cross analysis",
                    "prompt": f"{crossed[0]['title']} across {d1} and {d2} as a heatmap"})
    totals = [m for m in mets if (m["title"] or "").startswith(("Total", "Average"))]
    if totals:
        ts = ", ".join(t["title"] for t in totals[:3])
        out.append({"title": "Key metrics", "prompt": f"A performance report on {ts}"})

    if len(out) < 4 and len(classes) > 3:
        names = ", ".join(c["label"] for c in classes[3:6])
        out.append({"title": f"{classes[3]['label']} focus",
                    "prompt": f"Volumes and breakdowns for {names}"})
    return out[:4]


def _kind(name: str, expr: str) -> str:
    e = expr.lower()
    if name.endswith("_count") or "how many" in e or "number of" in e or "rejected" in name:
        return "count"
    if "average" in e or name.startswith("average"):
        return "average"
    if "sum of" in e or name.startswith("total"):
        return "sum"
    return "measure"


def _dimensions() -> list[dict]:
    wanted = {"status", "disposition", "outcome", "result", "spec_type",
              "check_type", "trial_type", "claim_type", "category", "country"}
    with connect(readonly=True) as con:
        cols = con.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'semantic' AND table_name LIKE 'v\\_%' ESCAPE '\\'"
        ).fetchall()
    return [{"view": f"semantic.{c['table_name']}", "column": c["column_name"]}
            for c in cols if c["column_name"] in wanted]


# -- metric / dimension resolution -------------------------------------------- #
_DIM_CACHE: dict[tuple, str | None] = {}


def _metric_dim(name: str, ontology: str = "cpg") -> str | None:
    """The metric's stored breakdown dimension (auto sources); CPG falls back to
    subject matching."""
    key = (ontology, name)
    if key not in _DIM_CACHE:
        try:
            with connect(readonly=True) as con:
                row = con.execute(
                    "SELECT dimension FROM semantic.metric_definition "
                    "WHERE name = %s AND ontology_id = %s", [name, ontology]).fetchone()
            _DIM_CACHE[key] = (row or {}).get("dimension")
        except Exception:  # noqa: BLE001
            _DIM_CACHE[key] = None
    stored = _DIM_CACHE[key]
    if stored:
        return stored
    n = name or ""
    if "formula" in n and "ingredient" not in n:
        return "status"
    if "batch" in n:
        return "disposition"
    if "trial" in n and "result" not in n:
        return "outcome"
    if "quality" in n:
        return "result"
    if "target" in n or "spec" in n:
        return "spec_type"
    if "measured" in n:
        return "check_type"
    if "claim" in n:
        return "claim_type"
    return None


def _pick_metrics(requirement: str, chosen: list[str] | None, ontology: str = "cpg",
                  limit: int = 6) -> list[dict]:
    """The metrics for this report: the user's picks, else matched to the text."""
    with connect(readonly=True) as con:
        rows = con.execute(
            "SELECT name, title, status, value_expr FROM semantic.metric_definition "
            "WHERE ontology_id = %s", [ontology]
        ).fetchall()
    by_name = {r["name"]: r for r in rows}
    picks: list[dict] = []
    seen: set[str] = set()

    def add(r):
        if r and r["name"] not in seen:
            seen.add(r["name"])
            picks.append({"name": r["name"], "title": r["title"],
                          "kind": _kind(r["name"], r["value_expr"] or "")})

    for name in (chosen or []):
        add(by_name.get(name))
    if not picks:
        q = (requirement or "").lower()
        # keyword subject match
        for r in rows:
            subj = r["title"].lower()
            if any(w in q for w in subj.split() if len(w) > 3):
                add(r)
        # RAG fallback
        if len(picks) < 3:
            try:
                from backend.app.rag.index import search
                titles = {r["title"].lower(): r for r in rows}
                for hit in search(requirement or "business performance", k=8):
                    add(titles.get((hit.get("term") or "").lower()))
                    if len(picks) >= limit:
                        break
            except Exception:  # noqa: BLE001
                pass
        # Vague prompts ("overall report", "generate report") still need a story.
        if not picks:
            prefer = sorted(
                rows,
                key=lambda r: (
                    0 if (r["title"] or "").lower().startswith(("total", "average", "number")) else 1,
                    r["title"] or "",
                ),
            )
            for r in prefer:
                add(r)
                if len(picks) >= limit:
                    break
    return picks[:limit]


# -- execution helpers -------------------------------------------------------- #
def _value(metric_id: str) -> tuple[float | None, str | None]:
    c = compile_sql(metric_id, entitlements=ENT)
    if not c.get("ok"):
        return None, None
    r = run_sql(c["data"]["sql"])
    if r.get("ok") and r.get("rows"):
        return r["rows"][0].get("value"), c["data"]["sql"]
    return None, c["data"]["sql"]


def _breakdown(metric_id: str, dim: str) -> tuple[list[dict], str | None]:
    c = compile_sql(metric_id, dimensions=[dim], grain=dim, entitlements=ENT)
    if not c.get("ok"):
        return [], None
    r = run_sql(c["data"]["sql"])
    return (r.get("rows") or []), c["data"]["sql"]


import re as _re

_B2 = _re.compile(r"^SELECT\s+(?P<expr>.+?)\s+AS\s+value\s+FROM\s+(?P<rest>.+)$",
                  _re.IGNORECASE | _re.DOTALL)
_PALETTE = ["#818cf8", "#34d399", "#38bdf8", "#fb7185", "#fbbf24", "#a78bfa", "#22d3ee", "#fb923c"]
# Modern-first order; each is used only where the data shape fits.
_CHART_ORDER = ["bar", "donut", "radar", "heatmap", "bubble", "treemap", "line", "pie"]


def _metric_dim2(name: str, ontology: str = "cpg") -> str | None:
    try:
        with connect() as con:
            row = con.execute("SELECT dimension2 FROM semantic.metric_definition "
                              "WHERE name = %s AND ontology_id = %s", [name, ontology]).fetchone()
        return (row or {}).get("dimension2")
    except Exception:  # noqa: BLE001
        return None


def _metric_base_sql(name: str, ontology: str) -> str | None:
    try:
        with connect() as con:
            row = con.execute(
                "SELECT base_sql FROM semantic.metric_definition WHERE name = %s "
                "ORDER BY (ontology_id = %s) DESC LIMIT 1", [name, ontology]).fetchone()
        return (row or {}).get("base_sql")
    except Exception:  # noqa: BLE001
        return None


def _breakdown2(name: str, d1: str, d2: str, ontology: str) -> tuple[list[dict], str | None]:
    """A cross-breakdown over two dimensions, for a heatmap."""
    base = _metric_base_sql(name, ontology)
    m = _B2.match((base or "").strip())
    if not m:
        return [], None
    sql = (f'SELECT "{d1}" AS d1, "{d2}" AS d2, {m.group("expr")} AS value '
           f'FROM {m.group("rest")} WHERE "{d1}" IS NOT NULL AND "{d2}" IS NOT NULL '
           f'GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 300')
    r = run_sql(sql)
    return (r.get("rows") or []), (sql if r.get("ok") else None)


def _applicable(t: str, n: int, has_dim2: bool) -> bool:
    if t == "heatmap":
        return has_dim2
    if t == "radar":
        return 3 <= n <= 8
    if t in ("donut", "pie"):
        return 2 <= n <= 8
    return n >= 2


def _chart_type(rows: list[dict], used: list[str], has_dim2: bool = False) -> str:
    """A modern chart type suited to the data, varied from ones already used."""
    n = len(rows)
    for t in _CHART_ORDER:
        if t not in used and _applicable(t, n, has_dim2):
            return t
    for t in _CHART_ORDER:
        if _applicable(t, n, has_dim2):
            return t
    return "bar"


def _echarts(rows: list[dict], chart: str, title: str) -> dict:
    cats = [str(r.get("dim")) for r in rows]
    vals = [_num(r.get("value")) for r in rows]
    if chart in ("donut", "pie"):
        radius = ["42%", "70%"] if chart == "donut" else "66%"
        total = sum(v for v in vals if isinstance(v, (int, float)))
        return {"title": {"show": False}, "tooltip": {"trigger": "item",
                "backgroundColor": "#18181b", "borderColor": "#3f3f46",
                "textStyle": {"color": "#fafafa"}},
                "legend": {"bottom": 0, "type": "scroll", "textStyle": {"color": "#a1a1aa"}},
                "color": _PALETTE,
                "graphic": [{"type": "text", "left": "center", "top": "42%",
                             "style": {"text": f"{int(total):,}" if float(total).is_integer() else f"{total:,.1f}",
                                       "fill": "#fafafa", "fontSize": 18, "fontWeight": 700,
                                       "textAlign": "center"}}] if chart == "donut" else [],
                "series": [{"type": "pie", "radius": radius, "center": ["50%", "46%"],
                            "avoidLabelOverlap": True,
                            "label": {"show": False}, "labelLine": {"show": False},
                            "itemStyle": {"borderRadius": 6, "borderColor": "#09090b", "borderWidth": 2},
                            "data": [{"name": c, "value": v} for c, v in zip(cats, vals)]}]}
    if chart == "treemap":
        return {"title": {"text": title, "left": "center"}, "tooltip": {"trigger": "item"},
                "color": _PALETTE,
                "series": [{"type": "treemap", "roam": False, "data": [
                    {"name": c, "value": v, "itemStyle": {"color": _PALETTE[i % len(_PALETTE)]}}
                    for i, (c, v) in enumerate(zip(cats, vals))]}]}
    if chart == "radar":
        mx = max(vals + [1])
        return {"title": {"text": title, "left": "center"}, "tooltip": {},
                "radar": {"indicator": [{"name": c, "max": mx} for c in cats], "radius": "60%"},
                "series": [{"type": "radar", "data": [{"value": vals, "name": title,
                            "areaStyle": {"opacity": 0.25}, "itemStyle": {"color": "#818cf8"},
                            "lineStyle": {"color": "#818cf8"}}]}]}
    if chart == "bubble":
        lo, hi = (min(vals) if vals else 0), (max(vals) if vals else 1)
        data = [[i, v, v] for i, v in enumerate(vals)]
        return {"title": {"text": title, "left": "center"}, "tooltip": {"trigger": "item"},
                "grid": {"left": 52, "right": 28, "top": 54, "bottom": 70, "containLabel": True},
                "xAxis": {"type": "category", "data": cats, "axisLabel": {"rotate": 24}},
                "yAxis": {"type": "value"},
                "visualMap": {"show": False, "dimension": 2, "min": lo, "max": hi,
                              "inRange": {"symbolSize": [14, 54],
                                          "color": ["#38bdf8", "#818cf8"]}},
                "series": [{"type": "scatter", "data": data}]}
    kind = "line" if chart == "line" else "bar"
    series = {"type": kind, "name": title, "data": vals}
    if kind == "bar":
        series["itemStyle"] = {"color": "#818cf8", "borderRadius": [4, 4, 0, 0]}
    else:
        series.update({"smooth": True, "areaStyle": {"opacity": 0.15},
                       "itemStyle": {"color": "#4a7fd6"}, "lineStyle": {"color": "#4a7fd6"}})
    return {"title": {"show": False}, "tooltip": {"trigger": "axis",
            "backgroundColor": "#18181b", "borderColor": "#3f3f46",
            "textStyle": {"color": "#fafafa"}},
            "grid": {"left": 16, "right": 16, "top": 16, "bottom": 8, "containLabel": True},
            "xAxis": {"type": "category", "data": cats,
                      "axisLabel": {"rotate": 40, "interval": 0, "hideOverlap": False, "color": "#a1a1aa", "fontSize": 11},
                      "axisLine": {"lineStyle": {"color": "#3f3f46"}}},
            "yAxis": {"type": "value", "axisLabel": {"color": "#a1a1aa"},
                      "splitLine": {"lineStyle": {"type": "dashed", "color": "#27272a"}}},
            "series": [series]}


def _echarts_heatmap(rows2: list[dict], title: str) -> dict:
    xs = sorted({str(r.get("d1")) for r in rows2})
    ys = sorted({str(r.get("d2")) for r in rows2})
    xi = {x: i for i, x in enumerate(xs)}
    yi = {y: i for i, y in enumerate(ys)}
    data = [[xi[str(r["d1"])], yi[str(r["d2"])], _num(r.get("value")) or 0] for r in rows2]
    mx = max([d[2] for d in data] + [1])
    return {"title": {"text": title, "left": "center"}, "tooltip": {"position": "top"},
            "grid": {"left": 90, "right": 24, "top": 54, "bottom": 90, "containLabel": True},
            "xAxis": {"type": "category", "data": xs, "splitArea": {"show": True},
                      "axisLabel": {"rotate": 30}},
            "yAxis": {"type": "category", "data": ys, "splitArea": {"show": True}},
            "visualMap": {"min": 0, "max": mx, "calculable": True, "orient": "horizontal",
                          "left": "center", "bottom": 0,
                          "inRange": {"color": ["#18181b", "#38bdf8", "#818cf8"]}},
            "series": [{"type": "heatmap", "data": data, "label": {"show": False},
                        "emphasis": {"itemStyle": {"shadowBlur": 8, "shadowColor": "rgba(0,0,0,0.4)"}}}]}


def _matrix(rows2: list[dict]) -> dict:
    """Full status × country grid. Missing combinations are 0, not dropped."""
    xs: list[str] = []
    ys: list[str] = []
    for r in rows2:
        a, b = str(r.get("d1")), str(r.get("d2"))
        if a not in xs:
            xs.append(a)
        if b not in ys:
            ys.append(b)
    xs, ys = xs[:16], ys[:14]
    look = {(str(r.get("d1")), str(r.get("d2"))): _num(r.get("value")) or 0 for r in rows2}
    cells = [{"x": x, "y": y, "value": look.get((x, y), 0)} for y in ys for x in xs]
    return {"x": xs, "y": ys, "cells": cells}


def _num(x):
    from decimal import Decimal
    if isinstance(x, Decimal):
        return int(x) if x == x.to_integral_value() else float(x)
    return x


# -- plan + generate ---------------------------------------------------------- #
def _depth(detail: str) -> dict:
    """How much of the story each detail level is allowed to show."""
    d = (detail or "").lower()
    if "executive" in d:
        return {"kpis": 3, "charts": 2, "insights": 3, "table": 6, "sql": False, "topup": 2}
    if "comprehensive" in d:
        return {"kpis": 6, "charts": 6, "insights": 8, "table": 40, "sql": True, "topup": 6}
    return {"kpis": 4, "charts": 4, "insights": 5, "table": 16, "sql": True, "topup": 4}


def _business_heading(metric_title: str, dim: str, dim2: str | None = None) -> str:
    """'Number of Adverse Event records by serious' → 'Adverse events by serious'."""
    subject = _subject(metric_title)
    if subject.endswith("Event"):
        subject = subject + "s"
    elif not subject.endswith("s") and " " not in subject:
        subject = subject  # keep a single proper name
    axis = dim.replace("_", " ")
    if dim2:
        return f"{subject} by {axis} and {dim2.replace('_', ' ')}"
    return f"{subject} by {axis}"


def plan(requirement: str, *, metrics: list[str] | None = None,
         detail: str = "detailed analytical report", ontology: str = "cpg") -> dict:
    """A report plan: KPIs + varied charts + a table, chosen from the data."""
    depth = _depth(detail)
    picks = _pick_metrics(requirement, metrics, ontology, limit=depth["kpis"] + depth["charts"])
    kpis = [p for p in picks if p["kind"] in ("sum", "average", "count")][:depth["kpis"]]
    chart_items = [p for p in picks if _metric_dim(p["name"], ontology)]

    # Only the fuller reports borrow extra metrics the question did not name.
    if len(chart_items) < depth["topup"]:
        have = {p["name"] for p in picks}
        with connect(readonly=True) as con:
            more = con.execute(
                "SELECT name, title, value_expr FROM semantic.metric_definition "
                "WHERE ontology_id = %s AND dimension IS NOT NULL", [ontology]).fetchall()
        for r in more:
            if r["name"] in have:
                continue
            item = {"name": r["name"], "title": r["title"],
                    "kind": _kind(r["name"], r["value_expr"] or "")}
            picks.append(item)
            chart_items.append(item)
            have.add(r["name"])
            if len(chart_items) >= depth["topup"]:
                break
    chart_items = chart_items[:depth["charts"]]
    return {"requirement": requirement, "detail": detail, "ontology": ontology,
            "depth": depth,
            "kpis": [p["name"] for p in kpis],
            "charts": [{"metric": p["name"], "dim": _metric_dim(p["name"], ontology)}
                       for p in chart_items],
            "metrics": picks}


def generate(requirement: str, *, title: str | None = None,
             metrics: list[str] | None = None, created_by: str = "anonymous",
             detail: str = "detailed analytical report", ontology: str = "cpg") -> dict:
    from backend.app.mcp import context as scope
    ontology = effective_ontology(ontology)
    tokens = scope.bind(None, ontology)
    try:
        return _generate(requirement, title=title, metrics=metrics,
                         created_by=created_by, detail=detail, ontology=ontology)
    finally:
        scope.reset(tokens)


def _generate(requirement: str, *, title: str | None, metrics: list[str] | None,
              created_by: str, detail: str, ontology: str) -> dict:
    the_plan = plan(requirement, metrics=metrics, detail=detail, ontology=ontology)
    depth = the_plan.get("depth") or _depth(detail)
    picks = {p["name"]: p for p in the_plan["metrics"]}
    sections: list[dict] = []
    sql_appendix: list[dict] = []
    insights: list[str] = []

    # KPI cards
    kpi_cards = []
    for name in the_plan["kpis"]:
        value, sql = _value(name)
        if value is not None:
            kpi_cards.append({"label": picks[name]["title"], "value": _num(value)})
            if sql:
                sql_appendix.append({"for": picks[name]["title"], "sql": sql})
    if kpi_cards:
        sections.append({"section_id": "kpis", "heading": "KPI overview",
                         "kind": "kpi", "cards": kpi_cards})

    # Varied, modern charts (bar / donut / radar / heatmap / bubble / treemap …)
    used_types: list[str] = []
    for item in the_plan["charts"]:
        if sum(1 for s in sections if s["kind"] == "chart") >= depth["charts"]:
            break
        name, dim = item["metric"], item["dim"]
        dim2 = _metric_dim2(name, ontology)
        rows, sql = _breakdown(name, dim)
        rows = [r for r in rows if r.get("dim") is not None]
        if len(rows) < 2:
            continue
        chart = _chart_type(rows, used_types, has_dim2=bool(dim2))

        if chart == "heatmap" and dim2:
            rows2, sql2 = _breakdown2(name, dim, dim2, ontology)
            if len(rows2) >= 2:
                used_types.append("heatmap")
                title_t = _business_heading(picks[name]["title"], dim, dim2)
                sections.append({
                    "section_id": f"chart_{name}", "heading": title_t, "kind": "chart",
                    "chart": "heatmap", "echarts": _echarts_heatmap(rows2, title_t),
                    "matrix": _matrix(rows2),
                    "rows": [{"dim": f"{r['d1']} / {r['d2']}", "value": _num(r.get("value"))}
                             for r in rows2[:60]],
                })
                if sql2:
                    sql_appendix.append({"for": title_t, "sql": sql2})
                top = max(rows2, key=lambda r: _num(r.get("value")) or 0)
                insights.append(
                    f"Largest {_subject(picks[name]['title']).lower()} group: "
                    f"{top['d1']} and {top['d2']} at {_num(top['value']):,}."
                )
                continue
            chart = _chart_type(rows, used_types + ["heatmap"], has_dim2=False)

        used_types.append(chart)
        title_t = _business_heading(picks[name]["title"], dim)
        sections.append({
            "section_id": f"chart_{name}", "heading": title_t, "kind": "chart",
            "chart": chart, "echarts": _echarts(rows, chart, title_t),
            "rows": [{"dim": r["dim"], "value": _num(r.get("value"))} for r in rows],
        })
        if sql:
            sql_appendix.append({"for": title_t, "sql": sql})
        top = max(rows, key=lambda r: _num(r.get("value")) or 0)
        low = min(rows, key=lambda r: _num(r.get("value")) or 0)
        insights.append(
            f"Highest {_subject(picks[name]['title']).lower()}: {top['dim']} ({_num(top['value']):,}). "
            f"Lowest: {low['dim']} ({_num(low['value']):,})."
        )

    # Guarantee a heatmap when the data supports a 2-D cross and none was drawn.
    if "heatmap" not in used_types and depth["charts"] >= 4:
        for p in the_plan["metrics"]:
            d1 = _metric_dim(p["name"], ontology)
            d2 = _metric_dim2(p["name"], ontology)
            if not (d1 and d2):
                continue
            rows2, sql2 = _breakdown2(p["name"], d1, d2, ontology)
            if len(rows2) >= 2 and len({r["d1"] for r in rows2}) >= 2 \
                    and len({r["d2"] for r in rows2}) >= 2:
                title_t = _business_heading(p["title"], d1, d2)
                sections.append({
                    "section_id": f"heat_{p['name']}", "heading": title_t, "kind": "chart",
                    "chart": "heatmap", "echarts": _echarts_heatmap(rows2, title_t),
                    "matrix": _matrix(rows2),
                    "rows": [{"dim": f"{r['d1']} / {r['d2']}", "value": _num(r.get("value"))}
                             for r in rows2[:60]],
                })
                if sql2:
                    sql_appendix.append({"for": title_t, "sql": sql2})
                used_types.append("heatmap")
                break

    # Detail table: the first chart's rows
    table_section = next((s for s in sections if s["kind"] == "chart"), None)
    if table_section and depth["table"]:
        sections.append({
            "section_id": "table",
            "heading": "Supporting figures",
            "kind": "table",
            "columns": ["Group", "Value"],
            "rows": [[r["dim"], r["value"]] for r in table_section["rows"][:depth["table"]]],
        })

    overview = {
        "title": title or _title(requirement),
        "objective": requirement or "Business performance overview",
        "dataset": f"{ontology} (Postgres)",
        "detail": detail,
        "metrics_used": [p["title"] for p in the_plan["metrics"]],
    }
    insights = insights[:depth["insights"]]
    if not depth["sql"]:
        sql_appendix = []
    summary = _exec_summary(overview["title"], kpi_cards, insights)
    body = {
        "id": str(uuid.uuid4()), "version": 1, "dynamic": True,
        "title": overview["title"], "audience": "manager", "approval_state": "draft",
        "overview": overview, "summary": summary,
        "kpis": kpi_cards, "sections": sections, "insights": insights,
        "sql_appendix": sql_appendix, "created_by": created_by,
    }
    _store(body)
    return body


def _title(requirement: str) -> str:
    r = (requirement or "").strip()
    if not r:
        return "Business Performance Report"
    words = r.split()
    return (" ".join(words[:7])).title() + (" Report" if "report" not in r.lower() else "")


def _exec_summary(title: str, kpis: list[dict], insights: list[str]) -> str:
    bits = [f"{k['label']}: {k['value']:,}" for k in kpis[:4]]
    lead = f"{title}. " + ("; ".join(bits) + ". " if bits else "")
    return (lead + " ".join(insights[:3])).strip() or f"{title}."


def _store(body: dict) -> None:
    """Persist as an immutable report_instance version (reuses the table)."""
    import hashlib
    with connect() as con:
        con.execute(
            """
            INSERT INTO app.report_instance
                (id, tenant_id, blueprint_id, blueprint_version, blueprint_hash,
                 data_snapshot, narrative, chart_specs, research_notes,
                 approval_state, created_by, trace_id)
            VALUES (%s::uuid, 'default', 'dynamic', %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, '[]'::jsonb,
                    %s, %s, %s)
            """,
            [body["id"], str(body["version"]),
             hashlib.sha256((body["title"]).encode()).hexdigest()[:16],
             json.dumps({"version": body["version"], "overview": body["overview"],
                         "kpis": body["kpis"], "insights": body["insights"],
                         "sql_appendix": body["sql_appendix"], "dynamic": True}),
             json.dumps({"title": body["title"], "summary": body["summary"],
                         "sections": body["sections"]}),
             json.dumps({s["section_id"]: s.get("echarts") for s in body["sections"]
                         if s.get("kind") == "chart"}),
             body["approval_state"], body["created_by"], "dynamic"],
        )
        con.commit()
