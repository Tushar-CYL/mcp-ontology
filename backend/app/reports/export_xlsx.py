"""Director workbook: report sheet, one data sheet, definitions, hidden SQL."""

from __future__ import annotations

import io


def to_xlsx(report: dict) -> bytes:
    import xlsxwriter
    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    section = (report.get("sections") or [{}])[0]
    rows = section.get("rows") or (report.get("data_snapshot") or {}).get("sections", {}).get("main") or []
    # Data is the left-hand sheet. The report, notes, and definitions sit to its right.
    data_sheet = book.add_worksheet("01_Data")
    report_sheet = book.add_worksheet("02_Report")
    notes = book.add_worksheet("03_Notes")
    defs = book.add_worksheet("99_Definitions")
    sql = book.add_worksheet("99_SQL")
    sql.hide()
    report_sheet.write(0, 0, report.get("title") or "Report")
    report_sheet.write(1, 0, f"Audience: {report.get('audience')}")
    report_sheet.write(2, 0, f"State: {report.get('approval_state')}")
    report_sheet.write(3, 0, report.get("summary") or "")
    headers = list(rows[0].keys()) if rows else ["value"]
    for col, name in enumerate(headers):
        data_sheet.write(0, col, name)
    for r, row in enumerate(rows, start=1):
        for c, name in enumerate(headers):
            data_sheet.write(r, c, row.get(name))
    if rows and "dim" in headers and "value" in headers:
        chart = book.add_chart({"type": "column"})
        chart.add_series({
            "name": "value",
            "categories": ["01_Data", 1, headers.index("dim"), len(rows), headers.index("dim")],
            "values": ["01_Data", 1, headers.index("value"), len(rows), headers.index("value")],
        })
        report_sheet.insert_chart("A6", chart)
    for i, note in enumerate(report.get("research_notes") or []):
        notes.write(i, 0, note.get("text") if isinstance(note, dict) else str(note))
    if not report.get("research_notes"):
        notes.write(0, 0, "No research notes on this version.")
    defs.write(0, 0, "blueprint")
    defs.write(0, 1, report.get("blueprint_id"))
    defs.write(1, 0, "sql_hash")
    defs.write(1, 1, (report.get("data_snapshot") or {}).get("sql_hash") or section.get("sql_hash") or "")
    sql.write(0, 0, "see sql_hash on 99_Definitions")
    if report.get("audience") == "director":
        report_sheet.activate()
    else:
        data_sheet.activate()
    book.close()
    return buf.getvalue()
