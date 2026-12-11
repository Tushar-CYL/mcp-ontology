"""Auto-build a Postgres data plane for an ontology the user already loaded.

The chat and reports run on Postgres governed metrics. CPG was mirrored into
Postgres up front; every other ontology the user built lives only in the graph
(DuckDB). So when such an ontology is selected and has no metrics yet, this
materialises its tables into ``src_<oid>`` straight from the graph the server
already has open, then auto-builds its ontology + metrics — once, cached. No
upload, no form: picking the dataset is enough.
"""

from __future__ import annotations

import json
import os
import threading

from backend.app.db.engine import connect
from backend.app.ingest.auto_metrics import build_metrics
from backend.app.ingest.auto_ontology import build_ontology
from backend.app.ingest.source_loader import _ensure_registry, _ident, schema_name

# Huge ontologies cannot be fully mirrored into the reporting DB. Cap rows and
# columns so chat/reports stay usable on multi-GB sources.
_DEFAULT_ROW_CAP = 25_000
_DEFAULT_COL_CAP = 40
_COL_PRIORITY = (
    "id", "key", "code", "name", "title", "status", "type", "category",
    "region", "country", "date", "amount", "qty", "quantity", "price", "total",
    "count", "flag", "phase", "severity",
)


def _row_cap() -> int:
    raw = (os.environ.get("STRATA_REPORT_MATERIALIZE_LIMIT") or "").strip()
    if not raw:
        return _DEFAULT_ROW_CAP
    try:
        return max(1_000, int(raw))
    except ValueError:
        return _DEFAULT_ROW_CAP


def _col_cap() -> int:
    raw = (os.environ.get("STRATA_REPORT_COLUMN_LIMIT") or "").strip()
    if not raw:
        return _DEFAULT_COL_CAP
    try:
        return max(8, int(raw))
    except ValueError:
        return _DEFAULT_COL_CAP


def _pick_columns(names: list[str], cap: int) -> list[str]:
    """Keep id / measure / category columns first; drop the long tail on wide tables."""
    # Preserve first occurrence order; ignore accidental duplicates.
    uniq: list[str] = []
    seen: set[str] = set()
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        uniq.append(n)
    if len(uniq) <= cap:
        return uniq
    scored: list[tuple[int, int, str]] = []
    for i, n in enumerate(uniq):
        low = n.lower()
        rank = 50
        if low == "id" or low.endswith("_id") or low.endswith("_key"):
            rank = 0
        else:
            for j, token in enumerate(_COL_PRIORITY):
                if token in low:
                    rank = min(rank, 1 + j)
                    break
        scored.append((rank, i, n))
    scored.sort()
    keep = [n for _, _, n in scored[:cap]]
    order = {n: i for i, n in enumerate(uniq)}
    keep.sort(key=lambda n: order[n])
    return keep


def has_metrics(oid: str) -> bool:
    try:
        with connect() as con:
            return con.execute("SELECT count(*) AS c FROM semantic.metric_definition "
                               "WHERE ontology_id = %s", [oid]).fetchone()["c"] > 0
    except Exception:  # noqa: BLE001
        return False


def _dedupe(names: list[str]) -> list[str]:
    out, seen = [], {}
    for n in names:
        c = _ident(n)
        if c in seen:
            seen[c] += 1
            c = f"{c}_{seen[c]}"
        else:
            seen[c] = 0
        out.append(c)
    return out


def _graph_sets(layer, oid: str) -> dict:
    """{postgres_table: graph_ref} for the ontology's member tables."""
    from knowledge_graph.explore import model
    m = model(layer, oid)
    out = {}
    for s in m["sets"].values():
        member, ref = s.get("member"), s.get("ref")
        if not member or not ref:
            continue
        table = _ident(member.split(".")[-1])
        out[table] = ref
    return out


def materialize(layer, oid: str) -> dict:
    """Copy the ontology's graph tables into the reporting database as src_<oid>
    (every column text), then build its ontology + metrics.

    Graph reads finish before any long reporting-DB write, and each table is
    committed on its own so other API requests are not stuck behind one huge
    DuckDB transaction.
    """
    g = layer.graph
    sets = _graph_sets(layer, oid)
    if not sets:
        raise ValueError(f"ontology {oid!r} has no graph tables to materialise")
    schema = schema_name(oid)

    # 1) Pull rows from the graph (hold that lock only for the read).
    cap = _row_cap()
    col_cap = _col_cap()
    payloads: list[tuple[str, list[str], list]] = []
    for table, ref in sets.items():
        with g.lock:
            desc = g.sql(f"DESCRIBE SELECT * FROM {ref}")
            # graph-internal columns (e.g. __row) are not business data
            keep = [str(r[0]) for r in desc if not str(r[0]).startswith("__")]
            keep = _pick_columns(keep, col_cap)
            if not keep:
                continue
            select = ", ".join('"' + c.replace('"', '""') + '"' for c in keep)
            rows = g.sql(f"SELECT {select} FROM {ref} LIMIT {int(cap)}")
        cols = _dedupe(keep)
        if not cols:
            continue
        payloads.append((table, cols, rows))

    if not payloads:
        raise ValueError(f"ontology {oid!r} has no loadable graph columns")

    # 2) Short transactions against the reporting DB.
    counts: dict[str, int] = {}
    with connect() as con:
        _ensure_registry(con)
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        con.execute(f'CREATE SCHEMA "{schema}"')

    for table, cols, rows in payloads:
        ddl = ", ".join(f'"{c}" TEXT' for c in cols)
        with connect() as con:
            con.execute(f'CREATE TABLE "{schema}"."{table}" ({ddl})')
            with con.cursor() as cur, cur.copy(
                    f'COPY "{schema}"."{table}" FROM STDIN') as cp:
                for row in rows:
                    cp.write_row([None if v is None else str(v) for v in row])
        counts[table] = len(rows)

    with connect() as con:
        con.execute(
            "INSERT INTO app.data_source (source_id, schema_name, origin, tables) "
            "VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (source_id) DO UPDATE SET "
            "schema_name = EXCLUDED.schema_name, origin = EXCLUDED.origin, "
            "tables = EXCLUDED.tables, loaded_at = now()",
            [oid, schema, f"graph:{oid}", json.dumps(counts)])

    build_ontology(oid)
    metrics = build_metrics(oid)
    return {"ontology": oid, "tables": len(counts), "rows": sum(counts.values()),
            "metrics": metrics["metrics"]}


_ERRORS: dict[str, str] = {}
_BACKFILLED: set[str] = set()
_LOCKS: dict[str, "threading.Lock"] = {}
_GUARD = threading.Lock()


def build_error(oid: str) -> str | None:
    """Why the last metric build for ``oid`` failed, if it did."""
    return _ERRORS.get(oid)


def ensure_metrics(layer, oid: str) -> bool:
    """Build a dataset's metrics from its graph data if it has none yet.

    Returns True when a build happened. Ontologies already in Postgres (e.g. CPG)
    are left alone. A failure is logged and kept (see ``build_error``) so the
    caller can say so plainly — never fall back to another dataset's metrics."""
    if not oid:
        return False
    if has_metrics(oid):
        _ERRORS.pop(oid, None)
        if oid not in _BACKFILLED:          # hand-made metrics (CPG) get dimensions once
            _BACKFILLED.add(oid)
            try:
                from backend.app.ingest.auto_metrics import backfill_dimensions
                backfill_dimensions(oid)
            except Exception:  # noqa: BLE001
                pass
        return False
    if layer is None:
        _ERRORS[oid] = "no graph is open for this dataset"
        return False
    # One build per dataset at a time: the chat starters and the report modal
    # open together, and two builds would both create src_<oid>.
    with _GUARD:
        lock = _LOCKS.setdefault(oid, threading.Lock())
    # Do not pile every HTTP worker behind the same long materialise — that
    # froze /api/health and made "Generate report" look broken.
    if not lock.acquire(blocking=False):
        # Soft "in progress" marker — UI polls; do not treat as a hard failure.
        _ERRORS[oid] = "preparing"
        return False
    try:
        if has_metrics(oid):            # another request finished it meanwhile
            _ERRORS.pop(oid, None)
            return False
        try:
            materialize(layer, oid)
            _ERRORS.pop(oid, None)
            return True
        except Exception as exc:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).exception("metric build failed for %s", oid)
            _ERRORS[oid] = str(exc)[:240]
            return False
    finally:
        lock.release()
