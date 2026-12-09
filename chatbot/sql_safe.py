"""Validate and (optionally) run read-only SQL with SQLGlot + ontology guards."""

from __future__ import annotations

import re
from typing import Any


FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|copy|export|pragma|call)\b",
    re.I,
)


def validate_sql(sql: str) -> tuple[bool, str]:
    text = (sql or "").strip().rstrip(";")
    if not text:
        return False, "empty SQL"
    if FORBIDDEN.search(text):
        return False, "only read-only SELECT queries are allowed"
    try:
        import sqlglot
        from sqlglot import exp
        trees = sqlglot.parse(text, read="duckdb")
        if not trees:
            return False, "could not parse SQL"
        for tree in trees:
            if tree is None:
                continue
            if not isinstance(tree, exp.Select) and not isinstance(tree, exp.Union):
                # WITH ... SELECT is still a Select under Query
                if not tree.find(exp.Select):
                    return False, "only SELECT statements are allowed"
    except Exception as exc:  # noqa: BLE001
        return False, f"SQL parse failed: {exc}"
    return True, "ok"


def try_run_ontology_sql(layer, ontology_id: str, question: str, client, max_rows: int = 40) -> dict[str, Any]:
    """Reuse ontology Ask SQL path when the question needs numbers — never invent blank tables."""
    q = f" {(question or '').lower()} "
    wants = any(w in q for w in (
        " how many ", " count ", " total ", " sum ", " average ", " avg ",
        " top ", " by ", " trend ", " distribution ",
    ))
    if not wants:
        return {}
    try:
        from ontology import ask as onto_ask
        out = onto_ask.ask(layer, ontology_id, question, client=client, max_rows=max_rows)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:240]}
    sql = (out.get("sql") or "").strip() or None
    if sql:
        ok, reason = validate_sql(sql)
        if not ok:
            return {"error": reason, "sql_rejected": sql}
    rows = out.get("rows") or []
    cols = out.get("columns") or []
    if not sql and not rows:
        return {}
    return {
        "sql": sql,
        "columns": cols,
        "rows": rows,
        "explanation": out.get("explanation") or "",
        "things": out.get("things") or [],
    }
