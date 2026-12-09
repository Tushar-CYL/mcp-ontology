"""Load any folder of CSVs into Postgres as a data source, and drop it again.

Dataset-agnostic: when a user connects a source it is loaded into its own schema
``src_<name>`` (every column TEXT, so nothing is rejected — typing happens later
in the ontology/metrics step), and recorded in ``app.data_source``. Removing the
source drops the schema and its registry row, so nothing is left behind.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from backend.app import kgstore
from backend.app.db.engine import connect


def _ident(name: str) -> str:
    out = re.sub(r"[^a-z0-9_]", "_", (name or "").strip().lower()).strip("_")
    return (out or "col")[:60]


def schema_name(source: str) -> str:
    return "src_" + _ident(source)


def _ensure_registry(con) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS app.data_source ("
        " source_id TEXT PRIMARY KEY, schema_name TEXT NOT NULL, origin TEXT,"
        " tables JSONB NOT NULL DEFAULT '{}'::jsonb,"
        " loaded_at TIMESTAMPTZ NOT NULL DEFAULT now())")


def _columns(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    cols, seen = [], {}
    for h in header:
        c = _ident(h)
        if c in seen:
            seen[c] += 1
            c = f"{c}_{seen[c]}"
        else:
            seen[c] = 0
        cols.append(c)
    return cols


def load_source(folder: str | Path, source: str) -> dict:
    """Load every CSV under ``folder`` into schema ``src_<source>``."""
    folder = Path(folder)
    csvs = sorted(folder.glob("*.csv"))
    if not csvs:
        raise ValueError(f"no CSV files found in {folder}")
    schema = schema_name(source)
    tables: dict[str, int] = {}
    with connect() as con:
        _ensure_registry(con)
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        con.execute(f'CREATE SCHEMA "{schema}"')
        for path in csvs:
            tname = _ident(path.stem)
            cols = _columns(path)
            ddl = ", ".join(f'"{c}" TEXT' for c in cols)
            con.execute(f'CREATE TABLE "{schema}"."{tname}" ({ddl})')
            copy_sql = f'COPY "{schema}"."{tname}" FROM STDIN WITH (FORMAT csv, HEADER true)'
            with path.open("rb") as fh, con.cursor() as cur, cur.copy(copy_sql) as cp:
                while True:
                    chunk = fh.read(1 << 20)
                    if not chunk:
                        break
                    cp.write(chunk)
            n = con.execute(f'SELECT count(*) AS n FROM "{schema}"."{tname}"').fetchone()["n"]
            tables[tname] = int(n)
        # the read-only query role must be able to read the new source
        try:
            con.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO reporting_ro')
            con.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO reporting_ro')
        except Exception:  # noqa: BLE001 - role may not exist in a bare DB
            pass
        con.execute(
            "INSERT INTO app.data_source (source_id, schema_name, origin, tables) "
            "VALUES (%s, %s, %s, %s::jsonb) "
            "ON CONFLICT (source_id) DO UPDATE SET schema_name = EXCLUDED.schema_name, "
            "origin = EXCLUDED.origin, tables = EXCLUDED.tables, loaded_at = now()",
            [source, schema, str(folder), json.dumps(tables)])
        con.commit()
    return {"source": source, "schema": schema, "tables": tables,
            "rows": sum(tables.values())}


def drop_source(source: str) -> dict:
    """Drop a loaded source: its schema and its registry row, plus any auto
    ontology / metrics generated for it."""
    schema = schema_name(source)
    with connect() as con:
        _ensure_registry(con)
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        con.execute("DELETE FROM app.data_source WHERE source_id = %s", [source])
        # auto-generated ontology + metrics for this source go too (if present)
        try:
            con.execute("DELETE FROM ontology.ontology_property WHERE class_id IN "
                        "(SELECT id FROM ontology.ontology_class WHERE ontology_id = %s)", [source])
            con.execute("DELETE FROM ontology.ontology_class WHERE ontology_id = %s", [source])
            con.execute("DELETE FROM semantic.metric_definition WHERE ontology_id = %s", [source])
        except Exception:  # noqa: BLE001 - tables may not have these rows
            pass
        try:  # the source's Concept subgraph
            kgstore.clear_source(con, source)
        except Exception:  # noqa: BLE001
            pass
        con.commit()
    return {"dropped": source, "schema": schema}


def list_sources() -> list[dict]:
    try:
        with connect() as con:
            _ensure_registry(con)
            rows = con.execute(
                "SELECT source_id, schema_name, tables, loaded_at FROM app.data_source "
                "ORDER BY loaded_at DESC").fetchall()
        return [{"source": r["source_id"], "schema": r["schema_name"],
                 "tables": r["tables"], "loaded_at": str(r["loaded_at"])} for r in rows]
    except Exception:  # noqa: BLE001
        return []


def source_tables(source: str) -> dict:
    """The loaded tables of a source, with their columns and row counts."""
    schema = schema_name(source)
    with connect(readonly=True) as con:
        cols = con.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = %s ORDER BY table_name, ordinal_position", [schema]).fetchall()
    out: dict[str, list[str]] = {}
    for r in cols:
        out.setdefault(r["table_name"], []).append(r["column_name"])
    return out
