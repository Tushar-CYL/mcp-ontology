"""Immutable report versions. A patch inserts a new row; it never updates the old one."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

from backend.app.sql.executor import run_sql

ROOT = Path(__file__).resolve().parent / "blueprints"

_SECTIONS = {
    "weekly_formula_review": {
        "title": "Weekly formula review",
        "audience": "director",
        "sql": "SELECT status AS dim, count(*)::bigint AS value FROM semantic.v_formula GROUP BY 1 ORDER BY 2 DESC",
        "heading": "Formulas by status",
    },
    "batch_disposition_review": {
        "title": "Batch disposition review",
        "audience": "director",
        "sql": "SELECT disposition AS dim, count(*)::bigint AS value FROM semantic.v_batch GROUP BY 1 ORDER BY 2 DESC",
        "heading": "Batches by disposition",
    },
    "quality_check_review": {
        "title": "Quality check review",
        "audience": "manager",
        "sql": "SELECT result AS dim, count(*)::bigint AS value FROM semantic.v_quality_check GROUP BY 1 ORDER BY 2 DESC",
        "heading": "Quality checks by result",
    },
    "trial_outcome_review": {
        "title": "Trial outcome review",
        "audience": "manager",
        "sql": "SELECT outcome AS dim, count(*)::bigint AS value FROM semantic.v_trial GROUP BY 1 ORDER BY 2 DESC",
        "heading": "Trials by outcome",
    },
    "formula_ingredient_review": {
        "title": "Formula ingredient review",
        "audience": "manager",
        "sql": "SELECT count(*)::bigint AS value FROM semantic.v_formula_ingredient",
        "heading": "Formula ingredient lines",
    },
}


def list_blueprints() -> list[dict]:
    out = []
    for key, spec in _SECTIONS.items():
        path = ROOT / f"{key}.json"
        if path.exists():
            out.append(json.loads(path.read_text(encoding="utf-8")))
        else:
            out.append({"report_id": key, "title": spec["title"], "audience": spec["audience"], "version": "1.0.0"})
    return out


def _run_section(spec: dict) -> dict:
    executed = run_sql(spec["sql"])
    rows = executed.get("rows") or []
    return {
        "section_id": "main",
        "heading": spec["heading"],
        "rows": rows,
        "sql": spec["sql"],
        "sql_hash": executed.get("sql_hash"),
        "result_hash": executed.get("result_hash"),
        "chart_spec": {"type": "bar", "encoding": {"x": "dim", "y": "value"}},
    }


def _summary(section: dict, role: str = "manager") -> str:
    return _business_summary(section.get("heading") or "Report", section.get("rows") or [], role)


def _business_summary(heading: str, rows: list, role: str) -> str:
    """Wording for a director or a manager. Every figure is taken from measured rows."""
    lead = "Decision brief." if role == "director" else "Working view."
    if not rows:
        return f"{lead} {heading}. No measured rows."
    if "dim" not in rows[0]:
        return f"{lead} {heading}: {int(rows[0].get('value') or 0):,}."
    ordered = sorted(rows, key=lambda r: int(r.get("value") or 0), reverse=True)
    bits = [f"{r.get('dim')}: {int(r.get('value') or 0):,}" for r in ordered[:6]]
    top = ordered[0]
    if role == "director":
        return (
            f"{lead} {heading}. Largest group is {top.get('dim')} "
            f"at {int(top.get('value') or 0):,}. " + "; ".join(bits) + "."
        )
    return f"{lead} {heading}. " + "; ".join(bits) + "."


def _chart_type(text: str) -> str:
    return "line" if "line" in (text or "").lower() else "bar"


def create_report(blueprint_id: str, *, role: str, created_by: str, trace_id: str) -> dict:
    spec = _SECTIONS.get(blueprint_id) or _SECTIONS["weekly_formula_review"]
    section = _run_section(spec)
    summary = _summary(section, role)
    body = {
        "id": str(uuid.uuid4()),
        "blueprint_id": blueprint_id if blueprint_id in _SECTIONS else "weekly_formula_review",
        "version": 1,
        "title": spec["title"],
        "audience": spec["audience"],
        "approval_state": "draft",
        "summary": summary,
        "sections": [{
            "section_id": section["section_id"],
            "heading": section["heading"],
            "narrative": summary,
            "rows": section["rows"],
            "chart_spec": section["chart_spec"],
            "sql_hash": section["sql_hash"],
        }],
        "research_notes": [],
        "trace_id": trace_id,
        "role": role,
        "created_by": created_by,
    }
    _insert(body, section)
    return body


def _insert(body: dict, section: dict) -> None:
    from backend.app.db.engine import connect
    blueprint_hash = hashlib.sha256(body["blueprint_id"].encode()).hexdigest()[:16]
    with connect() as con:
        con.execute(
            """
            INSERT INTO app.report_instance
                (id, tenant_id, blueprint_id, blueprint_version, blueprint_hash,
                 data_snapshot, narrative, chart_specs, research_notes,
                 approval_state, created_by, trace_id)
            VALUES (%s::uuid, 'default', %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb,
                    %s, %s, %s)
            """,
            [
                body["id"], body["blueprint_id"], str(body["version"]), blueprint_hash,
                json.dumps({"version": body["version"], "sections": {"main": section["rows"]},
                            "sql_hash": section.get("sql_hash"), "result_hash": section.get("result_hash")}),
                json.dumps({
                    "summary": body["summary"],
                    "title": body.get("title"),
                    "sections": body["sections"],
                }),
                json.dumps({"main": section["chart_spec"]}),
                json.dumps(body["research_notes"]),
                body["approval_state"], body.get("created_by"), body.get("trace_id") or "",
            ],
        )
        con.commit()


def get_report(report_id: str) -> dict | None:
    from backend.app.db.engine import connect
    with connect() as con:
        row = con.execute(
            "SELECT * FROM app.report_instance WHERE id = %s::uuid",
            [report_id],
        ).fetchone()
    if not row:
        return None
    narrative = row["narrative"] or {}
    snapshot = row["data_snapshot"] or {}
    return {
        "id": str(row["id"]),
        "blueprint_id": row["blueprint_id"],
        "version": int(snapshot.get("version") or row["blueprint_version"] or 1),
        "title": narrative.get("title") or (narrative.get("sections") or [{}])[0].get("heading") or row["blueprint_id"],
        "audience": "director" if "review" in row["blueprint_id"] and row["blueprint_id"].startswith(("weekly", "batch")) else "manager",
        "approval_state": row["approval_state"],
        "summary": narrative.get("summary") or "",
        "sections": narrative.get("sections") or [],
        "research_notes": row["research_notes"] or [],
        "data_snapshot": snapshot,
        "created_by": row["created_by"],
    }


def approve(report_id: str, role: str) -> dict:
    if role not in ("reviewer", "director"):
        raise PermissionError("only a reviewer can approve")
    current = get_report(report_id)
    if not current:
        raise KeyError("report not found")
    # New row, same numbers, approved. The draft row is left as it was.
    nxt = {**current, "id": str(uuid.uuid4()), "version": current["version"] + 1, "approval_state": "approved"}
    section = (current.get("sections") or [{}])[0]
    _insert(nxt, {
        "rows": (current.get("data_snapshot") or {}).get("sections", {}).get("main") or section.get("rows") or [],
        "chart_spec": section.get("chart_spec") or {},
        "sql_hash": (current.get("data_snapshot") or {}).get("sql_hash"),
        "result_hash": (current.get("data_snapshot") or {}).get("result_hash"),
    })
    return nxt


def patch(report_id: str, *, scope: str, text: str, role: str) -> dict:
    current = get_report(report_id)
    if not current:
        raise KeyError("report not found")
    rows = (current.get("data_snapshot") or {}).get("sections", {}).get("main") or []
    notes = list(current.get("research_notes") or [])
    summary = current.get("summary") or ""
    if scope == "report.research":
        notes.append({"text": text, "confidence": 0.5, "source": "user"})
    elif scope == "section.narrative":
        from backend.app.supervisor.policies import numbers_bound
        ok, _bad = numbers_bound(text, rows if isinstance(rows, list) else [])
        summary = text if ok else summary
    elif scope == "section.data_contract":
        spec = _SECTIONS.get(current["blueprint_id"])
        if spec:
            fresh = _run_section(spec)
            rows = fresh["rows"]
            summary = _summary(fresh, role)
    # section.chart only changes the chart spec; numbers stay.
    nxt = {
        **current,
        "id": str(uuid.uuid4()),
        "version": current["version"] + 1,
        "approval_state": "draft",
        "summary": summary,
        "research_notes": notes,
        "role": role,
    }
    section = (current.get("sections") or [{}])[0]
    if scope == "section.chart":
        section = {**section, "chart_spec": {"type": _chart_type(text), "encoding": {"x": "dim", "y": "value"}}}
    nxt["sections"] = [{**section, "narrative": summary, "rows": rows if isinstance(rows, list) else section.get("rows")}]
    _insert(nxt, {
        "rows": rows if isinstance(rows, list) else [],
        "chart_spec": nxt["sections"][0].get("chart_spec") or {},
        "sql_hash": (current.get("data_snapshot") or {}).get("sql_hash"),
        "result_hash": (current.get("data_snapshot") or {}).get("result_hash"),
    })
    return nxt


def instruct(report_id: str, text: str, role: str) -> dict:
    """Turn a typed change into a new report version. Counts stay on the measured rows."""
    q = f" {(text or '').lower()} "
    if any(w in q for w in (" research ", " look into ", " investigate ", " dig into ")):
        return patch(report_id, scope="report.research", text=text.strip(), role=role)
    if any(w in q for w in (" refresh ", " rerun ", " re-run ", " recount ", " update the data ", " update data ")):
        return patch(report_id, scope="section.data_contract", text=text.strip(), role=role)
    if any(w in q for w in (" chart ", " graph ", " line ", " bar ")):
        return patch(report_id, scope="section.chart", text=text.strip(), role=role)
    current = get_report(report_id)
    if not current:
        raise KeyError("report not found")
    rows = (current.get("data_snapshot") or {}).get("sections", {}).get("main") or []
    heading = (current.get("sections") or [{}])[0].get("heading") or current.get("title") or "Report"
    narrative = _business_summary(heading, rows if isinstance(rows, list) else [], role)
    return patch(report_id, scope="section.narrative", text=narrative, role=role)
