"""One-time move of an existing DuckDB graph file into Postgres.

    python -m scripts.migrate_duckdb_to_postgres                     # data/graphs/platform.duckdb
    python -m scripts.migrate_duckdb_to_postgres path/to/graph.duckdb
    python -m scripts.migrate_duckdb_to_postgres --check             # compare counts only

Stop the Strata server first: DuckDB locks the file while the server has it
open. Everything in the file is copied — the ontologies and their registry,
reviews and approvals, business rules, metric definitions, agents, the loaded
source tables and the knowledge graph (nodes and edges) — into the Postgres
schema the graph uses (``graph``). Each table is created from DuckDB's own
CREATE TABLE statement, translated, so its keys and constraints come along.

This is the ONLY module in Strata that still imports duckdb. When it has run
successfully, set STRATA_GRAPH_BACKEND=postgres (the default after the
migration) and the DuckDB file is no longer read.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_FILE = ROOT / "data" / "graphs" / "platform.duckdb"
_COMPLEX = ("[]", "STRUCT", "MAP", "UNION", "LIST")


def _pg_ddl(create_sql: str) -> str:
    from knowledge_graph.pg_store import translate
    return translate(create_sql.rstrip().rstrip(";"))


def _select_list(cols: list[tuple[str, str]]) -> str:
    """Read every value as text Postgres can parse; nested values as JSON."""
    parts = []
    for name, dtype in cols:
        q = '"' + name.replace('"', '""') + '"'
        t = dtype.upper()
        if any(k in t for k in _COMPLEX):
            parts.append(f"CAST(to_json({q}) AS VARCHAR)")
        elif t == "BLOB":
            parts.append(f"hex({q})")
        else:
            parts.append(f"CAST({q} AS VARCHAR)")
    return ", ".join(parts)


# Tables the graph build derives from the original source files. They are not
# copied: the normal build recreates them (in the background, per source),
# so moving an old file takes seconds instead of copying 100+ million rows.
_DERIVED_EXACT = {"nodes", "edges", "classes", "relations", "build_info",
                  "findings", "open_cache"}
_DERIVED_PREFIX = ("src_", "keyed_", "_kg_")


def _is_derived(name: str) -> bool:
    return name in _DERIVED_EXACT or name.startswith(_DERIVED_PREFIX)


def migrate(path: Path, schema: str, check_only: bool = False,
            copy_derived: bool = False) -> dict:
    import duckdb
    import psycopg

    from knowledge_graph.pg_store import pg_url

    url = pg_url()
    src = duckdb.connect(str(path), read_only=True)
    tables = src.execute(
        "SELECT table_name, sql, estimated_size FROM duckdb_tables() "
        "WHERE schema_name = 'main' ORDER BY table_name").fetchall()
    report = {"file": str(path), "schema": schema, "tables": [], "skipped": []}

    # Let the graph engine create its own tables (and the compat functions).
    # Only for this call: the process's other graphs must keep their own schemas.
    saved = {k: os.environ.get(k) for k in ("STRATA_GRAPH_BACKEND", "STRATA_GRAPH_SCHEMA")}
    os.environ["STRATA_GRAPH_BACKEND"] = "postgres"
    os.environ["STRATA_GRAPH_SCHEMA"] = schema
    try:
        from knowledge_graph.store import open_graph
        open_graph(path).close()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    with psycopg.connect(url, autocommit=True) as pg:
        pg.execute(f'SET search_path TO "{schema}", strata_compat, public')
        # Bulk-load settings for this session only.
        pg.execute("SET synchronous_commit = off")
        pg.execute("SET maintenance_work_mem = '512MB'")
        for name, create_sql, _est in tables:
            if not copy_derived and _is_derived(name):
                # Rebuilt from the original files by the normal build; copying
                # 100+ million derived rows would take many minutes for nothing.
                report["skipped"].append(name)
                # A half-finished earlier copy may have left some of it here;
                # stale build records would claim a source is built when its
                # tables are not. Empty it so the rebuild starts clean.
                if not check_only and pg.execute(
                        "SELECT to_regclass(%s) IS NOT NULL", [f'"{schema}"."{name}"']).fetchone()[0]:
                    if name.startswith(_DERIVED_PREFIX):
                        pg.execute(f'DROP TABLE IF EXISTS "{name}"')
                    else:
                        pg.execute(f'TRUNCATE "{name}"')
                continue
            n_src = src.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            exists = pg.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
                [schema, name]).fetchone()
            if check_only:
                n_pg = pg.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] if exists else None
                report["tables"].append({"table": name, "duckdb": n_src, "postgres": n_pg,
                                         "ok": n_pg == n_src})
                continue
            t0 = time.monotonic()
            if not exists:
                pg.execute(_pg_ddl(create_sql))
            pg.execute(f'TRUNCATE "{name}"')
            cols = src.execute(f'DESCRIBE "{name}"').fetchall()
            colspec = [(c[0], str(c[1])) for c in cols]
            pg_cols = {r[0] for r in pg.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s", [schema, name]).fetchall()}
            colspec = [c for c in colspec if c[0] in pg_cols]
            names = ", ".join('"' + c[0].replace('"', '""') + '"' for c in colspec)
            # Bulk path, not row by row: DuckDB writes the table as CSV with
            # its own multi-threaded writer, Postgres parses it with its own
            # COPY. Millions of rows take seconds instead of minutes.
            # NULL is an explicit \N so it never collides with ''.
            tmp = Path(tempfile.mkdtemp(prefix="strata_mig_")) / f"{name}.csv"
            try:
                src.execute(
                    f"COPY (SELECT {_select_list(colspec)} FROM \"{name}\") TO '{tmp.as_posix()}' "
                    "(FORMAT csv, HEADER false, NULLSTR '\\N', QUOTE '\"', ESCAPE '\"')")
                with pg.cursor() as pc, pc.copy(
                        f'COPY "{name}" ({names}) FROM STDIN '
                        "WITH (FORMAT csv, HEADER false, NULL '\\N', QUOTE '\"', ESCAPE '\"')") as cp, \
                        open(tmp, "rb") as fh:
                    while True:
                        chunk = fh.read(1 << 22)
                        if not chunk:
                            break
                        cp.write(chunk)
            finally:
                shutil.rmtree(tmp.parent, ignore_errors=True)
            n_pg = pg.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            report["tables"].append({"table": name, "duckdb": n_src, "postgres": n_pg,
                                     "ok": n_pg == n_src,
                                     "seconds": round(time.monotonic() - t0, 1)})
            print(f"  {name:<50} {n_src:>12,} -> {n_pg:>12,}  "
                  f"{'ok' if n_pg == n_src else 'MISMATCH'}", flush=True)
        if not check_only:
            for t in report["tables"]:          # only what was copied, not the whole DB
                pg.execute(f'ANALYZE "{t["table"]}"')
    src.close()
    report["ok"] = all(t["ok"] for t in report["tables"])
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", default=str(DEFAULT_FILE))
    ap.add_argument("--schema", default="graph", help="Postgres schema for the graph (default: graph)")
    ap.add_argument("--check", action="store_true", help="only compare row counts")
    ap.add_argument("--copy-graph", action="store_true",
                    help="also copy derived graph tables (nodes, edges, source copies) "
                         "instead of rebuilding them from the original files")
    args = ap.parse_args(argv)
    path = Path(args.file)
    if not path.exists():
        print(f"not found: {path}")
        return 2
    print(f"{'Checking' if args.check else 'Migrating'} {path} -> Postgres schema {args.schema!r}")
    try:
        report = migrate(path, args.schema, check_only=args.check,
                         copy_derived=args.copy_graph)
    except Exception as exc:  # noqa: BLE001
        if "lock" in str(exc).lower() or "being used by another process" in str(exc):
            print("The DuckDB file is in use. Stop the Strata server, then run this again.")
            return 3
        raise
    bad = [t for t in report["tables"] if not t["ok"]]
    print(f"\n{len(report['tables'])} tables copied, {len(bad)} mismatched; "
          f"{len(report['skipped'])} derived tables will be rebuilt from the source files.")
    for t in bad:
        print(f"  MISMATCH {t['table']}: duckdb={t['duckdb']} postgres={t['postgres']}")
    if report["ok"] and not args.check:
        print("\nDone. Start the server with STRATA_GRAPH_BACKEND=postgres "
              "(the default once this succeeds).")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
