"""Rich report export: an .xlsx that mirrors the on-screen report with **native,
editable Excel charts** — not images. Each chart becomes a real Excel chart bound
to a data range, so the user can change its type, colours and values in Excel.
Heatmaps become a pivot grid with a colour-scale, also fully editable.
"""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, LineChart, PieChart, RadarChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill

_HEAD = Font(bold=True, size=12)
_TITLE = Font(bold=True, size=16)
_YELLOW = PatternFill("solid", fgColor="FFE600")
_NUM = "#,##0.##"


def _native_chart(kind: str):
    if kind == "line":
        return LineChart()
    if kind == "pie":
        return PieChart()
    if kind == "donut":
        return DoughnutChart()
    if kind == "radar":
        c = RadarChart()
        c.type = "filled"
        return c
    return BarChart()   # bar / bubble / treemap → editable bar chart


def _one_dim_chart(wb, section: dict, idx: int) -> None:
    rows = section.get("rows") or []
    ws = wb.create_sheet(f"Chart {idx}")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 16
    ws["A1"] = section.get("heading") or f"Chart {idx}"
    ws["A1"].font = _HEAD
    ws["A3"] = "Category"
    ws["B3"] = "Value"
    ws["A3"].font = ws["B3"].font = _HEAD
    for i, r in enumerate(rows, start=4):
        ws.cell(row=i, column=1, value=r.get("dim"))
        ws.cell(row=i, column=2, value=r.get("value")).number_format = _NUM
    last = 3 + len(rows)

    chart = _native_chart(section.get("chart") or "bar")
    chart.title = section.get("heading")
    data = Reference(ws, min_col=2, min_row=3, max_row=last)
    cats = Reference(ws, min_col=1, min_row=4, max_row=last)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    chart.height, chart.width = 9, 17
    ws.add_chart(chart, "D3")


def _heatmap_sheet(wb, section: dict, idx: int) -> None:
    """A pivot grid (d1 rows × d2 cols) with a colour scale — an editable heatmap."""
    rows = section.get("rows") or []
    pairs = []
    for r in rows:
        dim = str(r.get("dim") or "")
        if " / " in dim:
            a, b = dim.split(" / ", 1)
            pairs.append((a, b, r.get("value") or 0))
    if not pairs:
        return _one_dim_chart(wb, section, idx)
    xs = sorted({a for a, _, _ in pairs})
    ys = sorted({b for _, b, _ in pairs})
    grid = {(a, b): v for a, b, v in pairs}

    ws = wb.create_sheet(f"Chart {idx}")
    ws["A1"] = section.get("heading") or f"Heatmap {idx}"
    ws["A1"].font = _HEAD
    ws.column_dimensions["A"].width = 24
    for j, y in enumerate(ys, start=2):
        ws.cell(row=3, column=j, value=y).font = _HEAD
    for i, x in enumerate(xs, start=4):
        ws.cell(row=i, column=1, value=x).font = _HEAD
        for j, y in enumerate(ys, start=2):
            ws.cell(row=i, column=j, value=grid.get((x, y), 0)).number_format = _NUM
    first_row, last_row = 4, 3 + len(xs)
    first_col = ws.cell(row=3, column=2).column_letter
    last_col = ws.cell(row=3, column=1 + len(ys)).column_letter
    rng = f"{first_col}{first_row}:{last_col}{last_row}"
    ws.conditional_formatting.add(rng, ColorScaleRule(
        start_type="min", start_color="17223F",
        mid_type="percentile", mid_value=50, mid_color="4A7FD6",
        end_type="max", end_color="FFE600"))


def to_xlsx_rich(report: dict, charts: list[dict] | None = None) -> bytes:
    """Build the workbook. ``charts`` (legacy PNGs) is ignored — charts are now
    rendered natively from the report data so they stay editable."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 22

    ws["A1"] = report.get("title") or "Report"
    ws["A1"].font = _TITLE
    overview = report.get("overview") or {}
    ws["A2"] = overview.get("objective") or ""
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws["A3"] = f"Dataset: {overview.get('dataset', '')} · {overview.get('detail', '')}"
    ws["A4"] = "Executive summary"
    ws["A4"].font = _HEAD
    ws["A5"] = report.get("summary") or ""
    ws["A5"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[5].height = 60

    row = 7
    ws.cell(row=row, column=1, value="KPIs").font = _HEAD
    row += 1
    for k in report.get("kpis") or []:
        ws.cell(row=row, column=1, value=k.get("label"))
        c = ws.cell(row=row, column=2, value=k.get("value"))
        c.number_format = _NUM
        c.fill = _YELLOW
        row += 1

    idx = 1
    for s in report.get("sections") or []:
        if s.get("kind") != "chart" or not s.get("rows"):
            continue
        if s.get("chart") == "heatmap":
            _heatmap_sheet(wb, s, idx)
        else:
            _one_dim_chart(wb, s, idx)
        idx += 1

    if report.get("insights"):
        isheet = wb.create_sheet("Insights")
        isheet.column_dimensions["A"].width = 100
        for i, txt in enumerate(report["insights"], start=1):
            isheet.cell(row=i, column=1, value=txt)

    if report.get("sql_appendix"):
        sq = wb.create_sheet("SQL")
        sq.column_dimensions["A"].width = 30
        sq.column_dimensions["B"].width = 120
        for i, item in enumerate(report["sql_appendix"], start=1):
            sq.cell(row=i, column=1, value=item.get("for"))
            sq.cell(row=i, column=2, value=item.get("sql"))

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()
