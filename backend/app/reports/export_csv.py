"""CSV bundle: HTML report, one CSV, definitions, manifest. Not a single flattened file."""

from __future__ import annotations

import csv
import io
import json
import zipfile


def to_zip(report: dict) -> bytes:
    section = (report.get("sections") or [{}])[0]
    rows = section.get("rows") or []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as bundle:
        html = (
            "<html><body><h1>" + (report.get("title") or "Report") + "</h1><p>"
            + (report.get("summary") or "") + "</p></body></html>"
        )
        bundle.writestr("report.html", html)
        data = io.StringIO()
        if rows:
            writer = csv.DictWriter(data, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        bundle.writestr("data/main.csv", "\ufeff" + data.getvalue())
        bundle.writestr("definitions.csv", "blueprint,sql_hash\n"
                        f"{report.get('blueprint_id')},{(report.get('data_snapshot') or {}).get('sql_hash') or ''}\n")
        bundle.writestr("manifest.json", json.dumps({
            "id": report.get("id"),
            "version": report.get("version"),
            "approval_state": report.get("approval_state"),
            "row_count": len(rows),
            "label": "report",
        }))
    return buf.getvalue()
