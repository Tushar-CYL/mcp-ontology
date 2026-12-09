"""Turn measured rows into an Apache ECharts option, server-side.

Chat with Data decides the surface (kpi / chart / table); when it is a chart or
a single KPI, this builds the ECharts ``option`` from the same rows the numbers
come from, so the client renders without re-deriving anything. A table needs no
spec. Every value in the spec comes straight from the rows — nothing is
computed here.
"""

from __future__ import annotations

import numbers
import re
from decimal import Decimal

_TIME = re.compile(r"^\s*\d{4}([-/](\d{1,2}|Q[1-4]|W\d{1,2}))?\b")


def _is_num(x) -> bool:
    return isinstance(x, (int, float, Decimal, numbers.Number)) and not isinstance(x, bool)


def _num(x):
    """A JSON-friendly number (Decimal -> int/float)."""
    if isinstance(x, Decimal):
        return int(x) if x == x.to_integral_value() else float(x)
    return x


def _looks_time(values: list[str]) -> bool:
    vals = [v for v in values if v]
    return bool(vals) and all(_TIME.match(str(v)) for v in vals)


# Words that ask for a picture, and the picture they ask for.
_CHART_WORDS = ("chart", "graph", "plot", "visual", "diagram", "pie", "donut", "doughnut",
                "bar", "line", "treemap", "heatmap", "histogram", "draw", "trend line")
# "line" and "area" are everyday data words (order line, therapeutic area):
# they name a chart type only as "line chart" / "area chart" / "trend".
_TYPE_WORDS = (("doughnut", "donut"), ("donut", "donut"), ("pie", "pie"),
               ("treemap", "treemap"), ("tree map", "treemap"),
               ("horizontal bar", "hbar"), ("column chart", "bar"), ("bar", "bar"),
               ("area chart", "area"), ("line chart", "line"), ("line graph", "line"),
               ("trend", "line"))
_PALETTE = ["#ffe600", "#4a7fd6", "#2ea37d", "#e8743b", "#9b7fd6", "#d64a7f",
            "#46b3c9", "#c9a646", "#7f8c8d", "#e84a5f"]


def _words(question: str) -> str:
    return " " + re.sub(r"[^a-z]+", " ", (question or "").lower()) + " "


# Stems count as a word start ("charts", "visualization"); short words must
# be whole words ("bar" chart, not "barcode").
_CHART_STEMS = ("chart", "graph", "plot", "visual", "diagram", "histogram",
                "treemap", "heatmap", "donut", "doughnut")
_CHART_EXACT = ("bar", "bars", "pie", "draw")


def wants_chart(question: str) -> bool:
    """Did the user ask for a picture? Only then is a chart drawn."""
    q = _words(question)
    return (any(f" {w}" in q for w in _CHART_STEMS)
            or any(f" {w} " in q for w in _CHART_EXACT))


def requested_type(question: str) -> str | None:
    q = _words(question)
    for word, kind in _TYPE_WORDS:
        if f" {word} " in q or (len(word) > 4 and f" {word}" in q):
            return kind
    return None


def _pick_type(categories: list[str], values: list, requested: str | None) -> str:
    """The chart that fits the data, unless the user named one.

    Time on the axis -> line; a few parts of a whole -> donut; very many
    categories -> treemap; long labels or many bars -> horizontal bar; else bar.
    """
    if requested:
        return requested
    n = len(categories)
    if _looks_time(categories):
        return "line"
    positive = all((v or 0) >= 0 for v in values)
    if 2 <= n <= 6 and positive:
        return "donut"
    if n > 25 and positive:
        return "treemap"
    if max((len(c) for c in categories), default=0) > 14 or n > 12:
        return "hbar"
    return "bar"


def _option(kind: str, categories: list[str], values: list, name: str,
            title: str | None) -> dict:
    head = {"title": ({"text": title} if title else {}), "color": _PALETTE}
    if kind in ("pie", "donut"):
        return {**head,
                "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
                "legend": {"bottom": 0, "type": "scroll"},
                "series": [{
                    "type": "pie", "name": name,
                    "radius": ["42%", "70%"] if kind == "donut" else "68%",
                    "itemStyle": {"borderRadius": 6, "borderColor": "#0b1020", "borderWidth": 2},
                    "label": {"formatter": "{b}: {d}%"},
                    "data": [{"name": c, "value": v} for c, v in zip(categories, values)]}]}
    if kind == "treemap":
        return {**head, "tooltip": {"trigger": "item"},
                "series": [{"type": "treemap", "name": name, "roam": False,
                            "breadcrumb": {"show": False},
                            "data": [{"name": c, "value": v}
                                     for c, v in zip(categories, values)]}]}
    if kind == "hbar":
        return {**head, "tooltip": {"trigger": "axis"},
                "grid": {"left": 12, "right": 32, "top": 32, "bottom": 16, "containLabel": True},
                "xAxis": {"type": "value"},
                "yAxis": {"type": "category", "data": list(reversed(categories)),
                          "axisLabel": {"width": 160, "overflow": "truncate"}},
                "series": [{"type": "bar", "name": name, "data": list(reversed(values)),
                            "itemStyle": {"color": "#ffe600", "borderRadius": [0, 4, 4, 0]}}]}
    line_like = kind in ("line", "area")
    series = {"type": "line" if line_like else "bar", "name": name, "data": values}
    if line_like:
        series.update({"smooth": True, "itemStyle": {"color": "#4a7fd6"},
                       "lineStyle": {"color": "#4a7fd6"}})
        if kind == "area":
            series["areaStyle"] = {"opacity": 0.2}
    else:
        series["itemStyle"] = {"color": "#ffe600", "borderRadius": [4, 4, 0, 0]}
    return {**head, "tooltip": {"trigger": "axis"},
            "grid": {"left": 48, "right": 24, "top": 40, "bottom": 40, "containLabel": True},
            "xAxis": {"type": "category", "data": categories,
                      "axisLabel": {"rotate": 24 if len(categories) > 6 else 0}},
            "yAxis": {"type": "value"}, "series": [series]}


def echarts_spec(columns: list[str], rows: list[list], *,
                 kind: str = "chart", title: str | None = None,
                 question: str = "") -> dict | None:
    """An ECharts spec for the rows, or ``None`` when a chart doesn't fit.

    Returns ``{"kind": <type>, "option": {...}}`` for a series - the type is
    the one named in the question, else the one the data's shape suits - or
    ``{"kind": "kpi", "value": v, "label": l}`` for a single number.
    """
    if not rows or not columns:
        return None
    ncols = len(columns)

    # the numeric column: the last column whose every cell is a number
    num_idx = None
    for i in range(ncols):
        if all(_is_num(r[i]) for r in rows if i < len(r)):
            num_idx = i
    if num_idx is None:
        return None
    values = [_num(r[num_idx]) for r in rows if num_idx < len(r)]

    # the category column: the first non-numeric column, if any
    cat_idx = next((i for i in range(ncols) if i != num_idx), None)

    if kind == "kpi" or (len(rows) == 1 and cat_idx is None):
        return {"kind": "kpi", "value": values[0], "label": title or columns[num_idx]}

    categories = ([str(r[cat_idx]) for r in rows if cat_idx < len(r)]
                  if cat_idx is not None else [columns[num_idx]])
    chart_type = _pick_type(categories, values, requested_type(question))
    return {"kind": chart_type,
            "option": _option(chart_type, categories, values, columns[num_idx], title)}
