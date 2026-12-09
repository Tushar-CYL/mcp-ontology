"""Run a validated statement as reporting_ro. Raw rows are not written to the audit log."""

from __future__ import annotations

import hashlib
import json
import threading
import time

from backend.app.config import reporting_role_url
from backend.app.db import duck
from backend.app.sql.validator import validate_sql


def run_sql(sql: str, *, row_cap: int = 50000) -> dict:
    ok, reason = validate_sql(sql)
    if not ok:
        return {"ok": False, "error": reason, "sql_hash": None, "rows": [], "columns": [], "row_count": 0}
    started = time.perf_counter()
    try:
        if duck.enabled():
            ctx = duck.connect(readonly=True, dict_rows=False)
        else:
            import psycopg
            ctx = psycopg.connect(reporting_role_url())
        with ctx as con:
            if duck.enabled():
                timer = threading.Timer(15.0, con.interrupt)     # the statement timeout
                timer.start()
            else:
                timer = None
                con.execute("SET LOCAL statement_timeout = '15s'")
                con.execute("SET LOCAL idle_in_transaction_session_timeout = '20s'")
            try:
                cur = con.execute(sql)
                columns = [d.name for d in cur.description or []]
                if len(columns) > 200:
                    return {"ok": False, "error": "column cap is 200", "rows": [], "columns": [], "row_count": 0}
                fetched = cur.fetchmany(row_cap + 1)
            finally:
                if timer is not None:
                    timer.cancel()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:240], "sql_hash": None, "rows": [], "columns": [], "row_count": 0}
    truncated = len(fetched) > row_cap
    raw = fetched[:row_cap]
    rows = [dict(zip(columns, row)) for row in raw]
    payload = json.dumps(rows, default=str, sort_keys=True)
    return {
        "ok": True,
        "error": None,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "sql_hash": hashlib.sha256(sql.encode()).hexdigest()[:16],
        "result_hash": hashlib.sha256(payload.encode()).hexdigest(),
    }
