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
import threading

from backend.app.db.engine import connect
from backend.app.ingest.auto_metrics import build_metrics
from backend.app.ingest.auto_ontology import build_ontology
from backend.app.ingest.source_loader import _ensure_registry, _ident, schema_name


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


def _same_database(graph) -> bool:
    """True when the graph lives in the same Postgres database as the metrics
    (the normal setup): then views can read it directly, with no copy."""
    from backend.app.db import duck
    if duck.enabled() or not getattr(graph, "pg_schema", None):
        return False                 # the embedded database is its own file: rows are copied
    try:
        from urllib.parse import urlparse

        from backend.app.config import database_url
        from knowledge_graph.pg_store import pg_url
        a, b = urlparse(pg_url()), urlparse(database_url())
        return (a.hostname, a.port, a.path) == (b.hostname, b.port, b.path)
    except Exception:  # noqa: BLE001
        return False


def _views_over_graph(g, oid: str, sets: dict) -> dict:
    """src_<oid>.<table> as views onto the graph's own tables — no copy."""
    schema = schema_name(oid)
    counts: dict[str, int] = {}
    with connect() as con:
        _ensure_registry(con)
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        con.execute(f'CREATE SCHEMA "{schema}"')
        for table, ref in sets.items():
            with g.lock:
                desc = g.sql(f"DESCRIBE SELECT * FROM {ref}")
                n = g.one(f"SELECT count(*) FROM {ref}") or 0
            keep = [str(r[0]) for r in desc if not str(r[0]).startswith("__")]
            if not keep:
                continue
            used: dict = {}
            select = []
            for c in keep:
                alias = _ident(c)
                while alias in used:
                    alias += "_"
                used[alias] = True
                # every column as text, exactly as the copied tables had it
                select.append(f'CAST("{c.replace(chr(34), chr(34) * 2)}" AS text) AS "{alias}"')
            target = f'"{g.pg_schema}".{ref}' if "." not in ref else ref
            con.execute(f'CREATE VIEW "{schema}"."{table}" AS SELECT {", ".join(select)} FROM {target}')
            counts[table] = int(n)
        try:
            con.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO reporting_ro')
            con.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO reporting_ro')
        except Exception:  # noqa: BLE001
            pass
        con.execute(
            "INSERT INTO app.data_source (source_id, schema_name, origin, tables) "
            "VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (source_id) DO UPDATE SET "
            "schema_name = EXCLUDED.schema_name, origin = EXCLUDED.origin, "
            "tables = EXCLUDED.tables, loaded_at = now()",
            [oid, schema, f"graph-view:{g.pg_schema}", json.dumps(counts)])
        con.commit()
    return counts


def materialize(layer, oid: str) -> dict:
    """Expose the ontology's graph tables to the metric layer as src_<oid>,
    then build its ontology + metrics. On Postgres (same database) these are
    views onto the graph — no second copy; otherwise the rows are copied."""
    g = layer.graph
    sets = _graph_sets(layer, oid)
    if not sets:
        raise ValueError(f"ontology {oid!r} has no graph tables to materialise")
    if _same_database(g):
        counts = _views_over_graph(g, oid, sets)
        build_ontology(oid)
        metrics = build_metrics(oid)
        return {"ontology": oid, "tables": len(counts), "rows": sum(counts.values()),
                "metrics": metrics["metrics"], "mode": "views"}
    schema = schema_name(oid)
    counts: dict[str, int] = {}
    with connect() as con:
        _ensure_registry(con)
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        con.execute(f'CREATE SCHEMA "{schema}"')
        for table, ref in sets.items():
            with g.lock:
                desc = g.sql(f"DESCRIBE SELECT * FROM {ref}")
                # graph-internal columns (e.g. __row) are not business data
                keep = [str(r[0]) for r in desc if not str(r[0]).startswith("__")]
                if not keep:
                    continue
                select = ", ".join('"' + c.replace('"', '""') + '"' for c in keep)
                rows = g.sql(f"SELECT {select} FROM {ref}")
            cols = _dedupe(keep)
            if not cols:
                continue
            ddl = ", ".join(f'"{c}" TEXT' for c in cols)
            con.execute(f'CREATE TABLE "{schema}"."{table}" ({ddl})')
            with con.cursor() as cur, cur.copy(
                    f'COPY "{schema}"."{table}" FROM STDIN') as cp:
                for row in rows:
                    cp.write_row([None if v is None else str(v) for v in row])
            counts[table] = len(rows)
        try:
            con.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO reporting_ro')
            con.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO reporting_ro')
        except Exception:  # noqa: BLE001
            pass
        con.execute(
            "INSERT INTO app.data_source (source_id, schema_name, origin, tables) "
            "VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (source_id) DO UPDATE SET "
            "schema_name = EXCLUDED.schema_name, origin = EXCLUDED.origin, "
            "tables = EXCLUDED.tables, loaded_at = now()",
            [oid, schema, f"graph:{oid}", json.dumps(counts)])
        con.commit()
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
    with lock:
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
