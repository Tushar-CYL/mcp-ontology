"""Layer 2: rows become nodes and edges, one source at a time.

Generated from the discovered ontology, so no dataset needs its own build
script. Three things are deliberately baked in here rather than left to be
remembered per dataset:

  EVERY SOURCE TABLE IS COPIED IN.
      A file source is read through `read_csv`/`read_parquet`/...; a database
      source is attached just long enough to copy its tables. After the build
      the graph is self-contained, so reopening an unchanged graph works
      without re-attaching anything (the old attach-on-build design broke the
      second process: `s.<table>` did not exist).

  JOIN ON THE NATURAL KEY, NEVER ON A COMPUTED ID.
      An expression in a join condition cannot be hash-joined, so a build that
      joined on `node_id(...)` ran for over ten minutes instead of 0.04
      seconds. Matching on `nkey`, a plain column, keeps it a hash join.

  EDGES ONLY BETWEEN NODES THAT EXIST.
      The join enforces it, and anything that falls out is counted rather than
      silently dropped — a row pointing at a missing customer is a finding
      about the data, not a row to lose.

Multi-source: `build_many` builds several sources into one graph. Every row
carries its `source_id`; class/relation codes and node ids include the source,
so two sources can both have a `Customer` and a key of `1` without colliding.
"""

from __future__ import annotations

import hashlib
import os
import json
import time

from ontology.discover import Ontology, stable_code
from ontology.schema import Schema

# Every source table is materialised under this prefix.
SRC = "src"

# The separator for composite keys. The unit separator cannot appear in a
# normal business value; keep it escaped (never a raw control character in the
# source) so an editor cannot silently mangle it.
KEY_SEP = "\u001f"


# ------------------------------------------------------------------ naming
def source_slug(source: str) -> str:
    """A filesystem/SQL-safe id for a source. Stable for the same input."""
    slug = "".join(c if c.isalnum() else "_" for c in str(source or "source"))
    slug = slug.strip("_")
    return (slug[-40:] or "source")


def _dest(slug: str, table: str) -> str:
    return qi(f"{SRC}_{slug}__{table}")


def _keyed(slug: str, table: str) -> str:
    return qi(f"keyed_{slug}__{table}")


def _table_exists(graph, name: str) -> bool:
    return bool(graph.one(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [name]))


def _drop_prefix(graph, prefix: str) -> None:
    for (name,) in graph.sql("SELECT table_name FROM duckdb_tables()"):
        if name.startswith(prefix):
            graph.con.execute(f'DROP TABLE IF EXISTS {qi(name)}')


# --------------------------------------------------------------- signature
def signature(schema: Schema, onto: Ontology, source: str = "") -> str:
    """What this graph was built FROM, in one short string.

    Covers the source name, every table and its row count, and the ontology -
    the same rows modelled differently is a different graph. Row counts rather
    than file mtimes, because a copied or re-exported file changes its
    timestamp without changing a thing.
    """
    parts = [source or schema.name, schema.origin, schema.name]
    for t in sorted(schema.tables, key=lambda x: x.name):
        parts.append(f"{t.name}:{t.row_count}:{len(t.columns)}")
    for c in sorted(onto.classes.values(), key=lambda x: x.name):
        parts.append(f"{c.name}:{c.key}")
    for r in sorted(onto.relations.values(), key=lambda x: x.name):
        parts.append(f"{r.name}:{r.domain}>{r.range}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def _signature_key(slug: str) -> str:
    return f"signature:{slug}"


TABLES_ONLY = "|tables-only"


def is_current(graph, schema: Schema, onto: Ontology,
               source: str = "") -> bool:
    """Is this graph already built from exactly this source and ontology?
    A tables-only load (see `materialise_only`) counts as current too: its
    tables are, and nobody asked for the graph rows."""
    slug = source_slug(source or schema.name)
    try:
        got = graph.one("SELECT value FROM build_info WHERE key = ?",
                        [_signature_key(slug)])
    except Exception:                             # noqa: BLE001 - old graph
        return False
    if not (bool(got) and got.removesuffix(TABLES_ONLY) == signature(schema, onto, source)):
        return False
    # The record alone is not proof: the source's tables must really be there
    # (a half-finished copy or a manual cleanup can leave the record behind).
    copied = schema.tables if (schema.readers or schema.origin) else []
    for table in copied:
        name = next((n for n in (f"keyed_{slug}__{table.name}", f"{SRC}_{slug}__{table.name}")
                     if _table_exists(graph, n)), None)
        if name is None:
            return False
        # Rebuildable tables are unlogged on Postgres: after a crash they
        # exist but are empty. A table that had rows must still have them.
        if (table.row_count or 0) > 0 and not graph.one(f"SELECT 1 FROM {qi(name)} LIMIT 1"):
            return False
    if not got.endswith(TABLES_ONLY) and onto.classes and not graph.one(
            "SELECT 1 FROM nodes WHERE source_id = ? LIMIT 1", [source or schema.name]):
        return False
    return True


def is_tables_only(graph, source: str) -> bool:
    got = graph.one("SELECT value FROM build_info WHERE key = ?",
                    [_signature_key(source_slug(source))])
    return bool(got) and str(got).endswith(TABLES_ONLY)


def materialise_only(graph, schema: Schema, onto: Ontology, source: str = "",
                     progress=None) -> dict:
    """Copy the source tables and register the source WITHOUT building nodes
    and edges. For a graph file of hundreds of millions of triples the
    nodes/edges tables (and their unique indexes, which must fit in memory)
    are what runs a laptop out of memory; the ontology, profiling and
    questions only need the tables."""
    writer = graph.writer() if hasattr(graph, "writer") else graph
    src = source or schema.name
    slug = source_slug(src)
    say = progress or (lambda _: None)
    t0 = time.monotonic()
    try:
        say(f"  reading the source ({len(schema.tables)} tables) - tables only, "
            "the knowledge-graph rows are skipped for a source this large")
        _materialise(writer, schema, src, slug, say)
        writer.con.execute("BEGIN TRANSACTION")
        clear_source(writer, src, drop_tables=False)
        _register_source(writer, schema, src)
        _register(writer, onto, src, slug)
        sig = signature(schema, onto, src) + TABLES_ONLY
        _set_info(writer, _signature_key(slug), sig)
        _set_info(writer, f"rejected:{slug}", "[]")
        _set_info(writer, f"source:{slug}", src)
        writer.con.execute(
            "UPDATE sources SET signature = ?, built_at = now(), status = 'built',"
            " tables = ?, rows = ? WHERE source_id = ?",
            [sig, len(schema.tables), sum(t.row_count or 0 for t in schema.tables), src])
        writer.con.execute("COMMIT")
    except Exception:
        try:
            writer.con.execute("ROLLBACK")
        except Exception:                          # noqa: BLE001
            pass
        raise
    finally:
        if writer is not graph:
            writer.con.close()
    say(f"  tables loaded in {time.monotonic() - t0:,.0f}s")
    return {"source": src, "nodes": 0, "edges": 0, "skipped_edges": 0, "rejected": [],
            "tables_only": True}


# ------------------------------------------------------------------- build
# ---------------------------------------------------------- postgres build
# On Postgres, nodes and edges are partitioned by source (see store.py). A
# build fills fresh, unattached tables for its source with several parallel
# connections - Postgres runs each INSERT on one core, the machine has many -
# builds their indexes once, then swaps them in with one short transaction.
# Readers keep seeing the previous graph until that swap, exactly as before.
PG_BUILD_WORKERS = int(os.environ.get("STRATA_BUILD_WORKERS", "6"))
CHUNK_ROWS = 250_000        # a table bigger than this is split across cores


def _part_tag(source: str) -> str:
    return hashlib.sha1(str(source).encode()).hexdigest()[:12]


def _planned_codes(graph, onto: Ontology, source: str, slug: str) -> tuple[dict, dict]:
    """The codes `_register` will assign, computed without writing anything,
    so the parallel build can use them before the swap registers them."""
    taken = {r[0] for r in graph.sql(
        "SELECT code FROM classes WHERE source_id <> ? "
        "UNION SELECT code FROM relations WHERE source_id <> ?", [source, source])}
    classes, relations = {}, {}
    for c in onto.classes.values():
        code = stable_code(f"{slug}|{c.name}", taken)
        taken.add(code)
        classes[c.name] = code
    for r in onto.relations.values():
        code = stable_code(f"{slug}|{r.domain}.{r.name}", taken)
        taken.add(code)
        relations[r.name] = code
    return classes, relations


def _parallel(graph, jobs, workers: int):
    """Run jobs(conn_graph) on their own connections; results in order."""
    from concurrent.futures import ThreadPoolExecutor
    if not jobs:
        return []

    def run(job):
        g = graph.writer()
        try:
            return job(g)
        finally:
            g.con.close()
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
        return list(pool.map(run, jobs))


def _materialise_pg(graph, schema: Schema, onto: Ontology, source: str, slug: str,
                    say=lambda _: None) -> None:
    """`_materialise` + `_materialise_keys`, one table per connection."""
    if not schema.readers:
        _materialise(graph, schema, source, slug, say)
        _materialise_keys(graph, schema, onto, source, slug, say)
        return
    t = time.monotonic()
    _drop_prefix(graph, f"{SRC}_{slug}__")
    _drop_prefix(graph, f"keyed_{slug}__")

    def copy(g, table, reader):
        query = reader.strip()
        dest = _dest(slug, table)
        statement = (f"CREATE TABLE {dest} AS {query}"
                     if query.upper().startswith(("WITH", "SELECT"))
                     else f"CREATE TABLE {dest} AS SELECT * FROM {query}")
        try:
            g.con.execute(statement)
        except Exception as exc:              # noqa: BLE001 - per table
            raise RuntimeError(f"could not materialise {table!r} from the reader: {exc}") from exc
    _parallel(graph, [(lambda g, tb=tb, rd=rd: copy(g, tb, rd))
                      for tb, rd in schema.readers.items()], PG_BUILD_WORKERS)

    def number(g, cls):
        src = _ref(g, schema, cls.table, source, slug)
        dest = _keyed(slug, cls.table)
        g.con.execute(f"DROP TABLE IF EXISTS {dest}")
        g.con.execute(f"CREATE TABLE {dest} AS SELECT *, "
                      f"CAST(row_number() OVER () AS VARCHAR) AS __row FROM {src}")
    keyless = list({c.table: c for c in onto.classes.values() if c.key_is_synthetic}.values())
    _parallel(graph, [(lambda g, c=c: number(g, c)) for c in keyless], PG_BUILD_WORKERS)
    say(f"  copied {len(schema.readers)} tables in parallel   {time.monotonic() - t:5.1f}s")


def _build_pg(graph, schema: Schema, onto: Ontology, source: str,
              echo: bool, progress) -> dict:
    src = source or schema.name
    slug = source_slug(src)
    say = progress or (lambda _: None)
    t0 = time.monotonic()
    writer = graph.writer()
    try:
        say(f"  reading the source ({len(schema.tables)} tables)")
        _materialise_pg(writer, schema, onto, src, slug, say)
        _index_for_postgres(writer, schema, onto, src, slug, say)

        tag = _part_tag(src)
        nt, et = f"nodes__{tag}_new", f"edges__{tag}_new"
        writer.con.execute(f"DROP TABLE IF EXISTS {nt}")
        writer.con.execute(f"DROP TABLE IF EXISTS {et}")
        writer.con.execute(f"CREATE UNLOGGED TABLE {nt} (LIKE nodes INCLUDING DEFAULTS)")
        writer.con.execute(f"CREATE UNLOGGED TABLE {et} (LIKE edges INCLUDING DEFAULTS)")
        writer.con.execute(f"CREATE UNIQUE INDEX ON {nt} (source_id, class, nkey)")

        class_codes, relation_codes = _planned_codes(writer, onto, src, slug)
        stats = {"source": src, "nodes": 0, "edges": 0, "skipped_edges": 0, "rejected": []}
        findings: list = []

        t = time.monotonic()
        rows_of = {t.name: (t.row_count or 0) for t in schema.tables}

        def chunks(table: str) -> list:
            n = rows_of.get(table, 0)
            k = 4 if n > CHUNK_ROWS * 3 else (2 if n > CHUNK_ROWS else 1)
            return [None] if k == 1 else [(k, i) for i in range(k)]
        classes = list(onto.classes.values())
        node_jobs = [(c, part) for c in classes for part in chunks(c.table)]
        counts = _parallel(writer, [
            (lambda g, c=c, part=part: _nodes(g, schema, c, class_codes[c.name], src, slug,
                                              echo, nodes_t=nt, part=part))
            for c, part in node_jobs], PG_BUILD_WORKERS)
        per_class: dict = {}
        for (c, _), n in zip(node_jobs, counts):
            per_class[c.name] = per_class.get(c.name, 0) + n
        for c in classes:
            stats["nodes"] += per_class.get(c.name, 0)
            say(f"  {c.name:<22} {per_class.get(c.name, 0):>10,} things")
        say(f"  things built in parallel            {time.monotonic() - t:5.1f}s")
        writer.con.execute(f"ANALYZE {nt}")

        t = time.monotonic()
        rels = [r for r in onto.relations.values() if not getattr(r, "custom", False)]
        edge_jobs = [(r, part) for r in rels for part in chunks(onto.classes[r.domain].table)]
        chunk_results = _parallel(writer, [
            (lambda g, r=r, part=part: _edges(g, schema, onto, r, relation_codes[r.name],
                                              class_codes, src, slug, echo, nodes_t=nt,
                                              edges_t=et, findings=[], part=part))
            for r, part in edge_jobs], PG_BUILD_WORKERS)
        totals: dict = {}
        for (r, _), (made, missed) in zip(edge_jobs, chunk_results):
            m0, x0 = totals.get(r.name, (0, 0))
            totals[r.name] = (m0 + made, x0 + missed)
        results = [totals[r.name] for r in rels]
        for r, (made, missed) in zip(rels, results):
            if missed:      # one finding per link, summed over its chunks
                findings.append(("orphan_reference", 2, r.name, src,
                                 f'{{"rows": {missed}, "relation": "{r.name}", '
                                 f'"points_at": "{r.range}", "source": "{_esc_json(src)}"}}'))
        for rel, (made, missed) in zip(rels, results):
            if rel.provenance != "measured" and made < LINK_MATCH * (made + missed):
                writer.con.execute(f"DELETE FROM {et} WHERE rel = ?", [relation_codes[rel.name]])
                findings[:] = [f for f in findings if f[2] != rel.name]
                stats["rejected"].append(rel.name)
                say(f"  {rel.name:<22} rejected: only {made:,} of {made + missed:,} rows matched")
                continue
            stats["edges"] += made
            stats["skipped_edges"] += missed
            extra = f"  ({missed:,} had no match)" if missed else ""
            say(f"  {rel.name:<22} {made:>10,} links{extra}")
        say(f"  links built in parallel             {time.monotonic() - t:5.1f}s")

        if getattr(schema, "triples", None):
            made, missed = _triple_edges(writer, schema, onto, src, slug, class_codes,
                                         relation_codes, echo, nodes_t=nt, edges_t=et,
                                         findings=findings)
            stats["edges"] += made
            stats["skipped_edges"] += missed

        # Indexes once, after the data (much faster than row by row), and a
        # CHECK so attaching the partition needs no scan.
        t = time.monotonic()
        lit = ql(src)
        # Index builds on these tables take only a SHARE lock, so they run
        # side by side on separate connections.
        index_sql = [f"CREATE UNIQUE INDEX ON {nt} (source_id, id)",
                     f"CREATE INDEX ON {nt} (id)",
                     f"CREATE UNIQUE INDEX ON {et} (source_id, src, rel, dst, valid_from)",
                     f"CREATE INDEX ON {et} (dst)",
                     f"CREATE INDEX ON {et} (source_id, rel)"]
        _parallel(writer, [(lambda g, q=q: g.con.execute(q)) for q in index_sql], PG_BUILD_WORKERS)
        for sql in (f"ALTER TABLE {nt} ADD CONSTRAINT {nt}_src CHECK (source_id = {lit})",
                    f"ALTER TABLE {et} ADD CONSTRAINT {et}_src CHECK (source_id = {lit})",
                    f"ANALYZE {et}"):
            writer.con.execute(sql)
        say(f"  indexed the new graph               {time.monotonic() - t:5.1f}s")

        # The swap: one short transaction. Readers see the old graph until COMMIT.
        sig = signature(schema, onto, src)
        writer.con.execute("BEGIN")
        for table in ("classes", "relations", "findings"):
            writer.con.execute(f"DELETE FROM {table} WHERE source_id = ?", [src])
        writer.con.execute("DELETE FROM build_info WHERE key = ?", [_signature_key(slug)])
        _register_source(writer, schema, src)
        got_classes, got_relations = _register(writer, onto, src, slug)
        if got_classes != class_codes or got_relations != relation_codes:
            raise RuntimeError("class codes changed during the build; build again")
        for f in findings:
            writer.con.execute(
                "INSERT INTO findings(rule, severity, subject, source_id, detail) "
                "VALUES (?, ?, ?, ?, ?)", list(f))
        for parent, new in (("nodes", nt), ("edges", et)):
            final = f"{parent}__{tag}"
            if writer.one("SELECT to_regclass(?) IS NOT NULL", [final]):
                writer.con.execute(f"ALTER TABLE {parent} DETACH PARTITION {final}")
                writer.con.execute(f"DROP TABLE {final}")
            # rows a pre-partition graph left in the default partition
            writer.con.execute(f"DELETE FROM {parent}__default WHERE source_id = ?", [src])
            writer.con.execute(f"ALTER TABLE {new} RENAME TO {final}")
            writer.con.execute(f"ALTER TABLE {parent} ATTACH PARTITION {final} FOR VALUES IN ({lit})")
        _set_info(writer, _signature_key(slug), sig)
        _set_info(writer, f"rejected:{slug}", json.dumps(stats["rejected"]))
        _set_info(writer, f"source:{slug}", src)
        writer.con.execute(
            "UPDATE sources SET signature = ?, built_at = now(), status = 'built',"
            " tables = ?, rows = ? WHERE source_id = ?",
            [sig, len(schema.tables), sum(t.row_count or 0 for t in schema.tables), src])
        writer.con.execute("COMMIT")
        say(f"  built in {time.monotonic() - t0:,.0f}s")
        return stats
    except Exception:
        try:
            writer.con.execute("ROLLBACK")
        except Exception:                          # noqa: BLE001
            pass
        raise
    finally:
        writer.con.close()


def _drop_source_partitions(graph, source: str) -> None:
    tag = _part_tag(source)
    for parent in ("nodes", "edges"):
        for name in (f"{parent}__{tag}", f"{parent}__{tag}_new"):
            if graph.one("SELECT to_regclass(?) IS NOT NULL", [name]):
                if not name.endswith("_new"):
                    graph.con.execute(f"ALTER TABLE {parent} DETACH PARTITION {name}")
                graph.con.execute(f"DROP TABLE {name}")


def build(graph, schema: Schema, onto: Ontology, source: str = "",
          echo: bool = False, progress=None) -> dict:
    """Populate one source in the graph. Returns counts.

    The build runs on its own connection inside one transaction (see
    `Graph.writer`): readers are never blocked and see the previous data
    until the new data commits; a failed build rolls back completely.
    """
    from knowledge_graph.store import backend as _backend
    if _backend() == "postgres" and getattr(graph, "pg_schema", None):
        return _build_pg(graph, schema, onto, source, echo, progress)
    writer = graph.writer() if hasattr(graph, "writer") else graph
    if writer is graph:
        with graph.lock:
            return _build(graph, schema, onto, source, echo, progress)
    src = source or schema.name
    slug = source_slug(src)
    say = progress or (lambda _: None)
    try:
        # Phase 1, outside the transaction: copy the raw tables under fresh
        # names. Attached databases (SQLite, Postgres) cannot be detached
        # while a transaction has touched them, and the copies are new tables
        # that no reader depends on yet.
        say(f"  reading the source ({len(schema.tables)} tables)")
        _materialise(writer, schema, src, slug, say)
        _materialise_keys(writer, schema, onto, src, slug, say)
        # Phase 2, atomic: replace the graph rows. Readers keep the previous
        # graph until COMMIT; a failure rolls back to it.
        writer.con.execute("BEGIN TRANSACTION")
        stats = _build(writer, schema, onto, source, echo, progress,
                       materialised=True)
        writer.con.execute("COMMIT")
        return stats
    except Exception:
        try:
            writer.con.execute("ROLLBACK")
        except Exception:                          # noqa: BLE001 - already closed
            pass
        raise
    finally:
        writer.con.close()


def _build(graph, schema: Schema, onto: Ontology, source: str,
           echo: bool, progress, materialised: bool = False) -> dict:
    """The build itself (called with the graph lock held).

    `progress` is called with a line of text after each step. Building a large
    source takes minutes, and a program that prints nothing for minutes looks
    hung - people kill it and report it as broken.
    """
    src = source or schema.name
    slug = source_slug(src)
    say = progress or (lambda _: None)
    t0 = time.monotonic()

    clear_source(graph, src, drop_tables=not materialised)
    _register_source(graph, schema, src)

    if not materialised:
        say(f"  reading the source ({len(schema.tables)} tables)")
        _materialise(graph, schema, src, slug, say)
        _materialise_keys(graph, schema, onto, src, slug, say)
    _index_for_postgres(graph, schema, onto, src, slug, say)

    class_codes, relation_codes = _register(graph, onto, src, slug)

    stats = {"source": src, "nodes": 0, "edges": 0, "skipped_edges": 0,
             "rejected": []}
    for cls in onto.classes.values():
        t = time.monotonic()
        n = _nodes(graph, schema, cls, class_codes[cls.name], src, slug, echo)
        stats["nodes"] += n
        say(f"  {cls.name:<22} {n:>10,} things      "
            f"{time.monotonic() - t:5.1f}s")
    # Postgres plans the link joins from table statistics. Right after the
    # inserts above they still say "about 1 row" for this source, which makes
    # it choose nested loops that take minutes instead of a hash join that
    # takes seconds. Refresh them before building links.
    from knowledge_graph.store import backend as _backend
    if _backend() == "postgres":
        graph.con.execute("ANALYZE nodes")
    for rel in onto.relations.values():
        if getattr(rel, "custom", False):
            continue                 # built from the triples table below
        t = time.monotonic()
        made, missed = _edges(graph, schema, onto, rel,
                              relation_codes[rel.name], class_codes,
                              src, slug, echo)
        # A GUESSED link is checked against the data: if most rows point at
        # nothing, it was a coincidence of column names, not a relationship.
        if rel.provenance != "measured" and made < LINK_MATCH * (made + missed):
            graph.con.execute(
                "DELETE FROM edges WHERE source_id = ? AND rel = ?",
                [src, relation_codes[rel.name]])
            stats["rejected"].append(rel.name)
            say(f"  {rel.name:<22} rejected: only {made:,} of "
                f"{made + missed:,} rows matched")
            continue
        stats["edges"] += made
        stats["skipped_edges"] += missed
        extra = f"  ({missed:,} had no match)" if missed else ""
        say(f"  {rel.name:<22} {made:>10,} links       "
            f"{time.monotonic() - t:5.1f}s{extra}")

    if getattr(schema, "triples", None):
        t = time.monotonic()
        made, missed = _triple_edges(graph, schema, onto, src, slug,
                                     class_codes, relation_codes, echo)
        stats["edges"] += made
        stats["skipped_edges"] += missed
        extra = f"  ({missed:,} could not be matched)" if missed else ""
        say(f"  triples               {made:>10,} links       "
            f"{time.monotonic() - t:5.1f}s{extra}")

    from knowledge_graph.store import backend
    if backend() == "postgres":
        graph.con.execute("ANALYZE nodes")
        graph.con.execute("ANALYZE edges")

    sig = signature(schema, onto, src)
    _set_info(graph, _signature_key(slug), sig)
    _set_info(graph, f"rejected:{slug}", json.dumps(stats["rejected"]))
    _set_info(graph, f"source:{slug}", src)
    graph.con.execute(
        "UPDATE sources SET signature = ?, built_at = now(), status = 'built',"
        " tables = ?, rows = ? WHERE source_id = ?",
        [sig, len(schema.tables), sum(t.row_count or 0 for t in schema.tables),
         src])
    say(f"  built in {time.monotonic() - t0:,.0f}s")
    return stats


LINK_MATCH = 0.5        # a guessed link must match at least half its rows


def _index_for_postgres(graph, schema: Schema, onto: Ontology, source: str,
                        slug: str, say=lambda _: None) -> None:
    """Index what the graph looks records up by — on Postgres only.

    DuckDB scans columns fast enough that it never needed indexes; Postgres
    does. Every lookup the explorer, validation and edge builder make is a
    key or link column compared as text (`CAST(col AS VARCHAR) = ...`), so
    that is exactly the expression indexed. `ANALYZE` gives the planner the
    row counts it needs to pick hash joins over nested loops."""
    from knowledge_graph.store import backend
    if backend() != "postgres":
        return
    t = time.monotonic()
    # (nodes/edges indexes are part of the partitioned tables, see store.py)
    # (no separate nodes(class) index: every node query also filters by
    # source_id, which the (source_id, class, nkey) unique index covers)
    graph.con.execute("DROP INDEX IF EXISTS nodes_id_class_idx")
    cols_by_table: dict[str, set] = {}
    for cls in onto.classes.values():
        keys = ["__row"] if cls.key_is_synthetic else list(cls.key_columns or [cls.key])
        cols_by_table.setdefault(cls.table, set()).update(k for k in keys if k)
    for rel in onto.relations.values():
        if getattr(rel, "custom", False) or not getattr(rel, "column", None):
            continue
        dom = onto.classes.get(rel.domain)
        if dom is not None:
            cols_by_table.setdefault(dom.table, set()).add(rel.column)
    def index_table(g, table, cols):
        ref = _ref(g, schema, table, source, slug)
        name = ref.strip('"')
        n = 0
        for col in cols:
            idx = "ix_" + hashlib.sha1(f"{name}.{col}".encode()).hexdigest()[:16]
            try:
                g.con.execute(
                    f"CREATE INDEX IF NOT EXISTS {idx} ON {ref} ((CAST({qi(col)} AS VARCHAR)))")
                n += 1
            except Exception:                       # noqa: BLE001 - a missing column
                pass
        try:
            g.con.execute(f"ANALYZE {ref}")
        except Exception:                           # noqa: BLE001
            pass
        return n
    # One index per connection, several at once (a table with many
    # indexes no longer holds the others up), then statistics per table.
    def one_index(g, table, col):
        ref = _ref(g, schema, table, source, slug)
        idx = "ix_" + hashlib.sha1(f"{ref.strip(chr(34))}.{col}".encode()).hexdigest()[:16]
        try:
            g.con.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {ref} ((CAST({qi(col)} AS VARCHAR)))")
            return 1
        except Exception:                           # noqa: BLE001 - a missing column
            return 0
    made = sum(_parallel(graph, [(lambda g, t=t, c=c: one_index(g, t, c))
                                 for t, cols in cols_by_table.items() for c in cols],
                         PG_BUILD_WORKERS))

    def analyze(g, table):
        try:
            g.con.execute(f"ANALYZE {_ref(g, schema, table, source, slug)}")
        except Exception:                           # noqa: BLE001
            pass
    _parallel(graph, [(lambda g, t=t: analyze(g, t)) for t in cols_by_table], PG_BUILD_WORKERS)
    say(f"  indexed {made} key/link columns       {time.monotonic() - t:5.1f}s")


def rejected_links(graph, source: str) -> list[str]:
    """Guessed links the last build rejected for this source."""
    raw = graph.one("SELECT value FROM build_info WHERE key = ?",
                    [f"rejected:{source_slug(source)}"])
    return json.loads(raw) if raw else []


def build_many(graph, bundles, echo: bool = False, progress=None) -> dict:
    """Build several sources into one graph.

    `bundles` is a list of `(schema, ontology, source_name)` tuples. One bad
    source must not take the others down: its error is recorded in the graph's
    findings and the remaining sources still build.
    """
    results: dict = {}
    for schema, onto, source in bundles:
        try:
            results[source] = build(graph, schema, onto, source,
                                    echo=echo, progress=progress)
        except Exception as exc:                  # noqa: BLE001 - isolate it
            results[source] = {"source": source, "error": f"{type(exc).__name__}: {exc}"}
            graph.con.execute(
                "INSERT INTO findings(rule, severity, subject, source_id, detail)"
                " VALUES ('source_build_failed', 2, ?, ?, ?)",
                [source, source, f'{{"error": "{_esc_json(str(exc))}"}}'])
    return results


def clear_source(graph, source: str, drop_tables: bool = True) -> None:
    """Remove one source's rows (and, unless told otherwise, its
    materialised tables) before a rebuild."""
    if not source:
        return
    slug = source_slug(source)
    if getattr(graph, "pg_schema", None):
        _drop_source_partitions(graph, source)          # instant on Postgres
    graph.con.execute("DELETE FROM edges WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM nodes WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM classes WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM relations WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM findings WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM build_info WHERE key = ?",
                      [_signature_key(slug)])
    graph.con.execute("DELETE FROM sources WHERE source_id = ?", [source])
    if drop_tables:
        _drop_prefix(graph, f"{SRC}_{slug}__")
        _drop_prefix(graph, f"keyed_{slug}__")


# ------------------------------------------------------------- registry
def _set_info(graph, key: str, value: str) -> None:
    graph.con.execute("DELETE FROM build_info WHERE key = ?", [key])
    graph.con.execute("INSERT INTO build_info(key, value) VALUES (?, ?)",
                      [key, value])


def _register_source(graph, schema: Schema, source: str) -> None:
    graph.con.execute("DELETE FROM sources WHERE source_id = ?", [source])
    graph.con.execute(
        "INSERT INTO sources(source_id, name, origin, kind, status)"
        " VALUES (?, ?, ?, ?, 'building')",
        [source, source, schema.origin,
         "files" if schema.readers else "database"])


def _register(graph, onto: Ontology, source: str, slug: str) -> tuple[dict, dict]:
    """Store the ontology next to the data it describes, so the graph is
    self-explaining: anyone opening the file can see what the codes mean.

    Codes are derived from `source|name`, not from the ontology's own numbering,
    so two sources cannot collide on a code and a rebuild cannot renumber the
    existing rows.
    """
    graph.con.execute("DELETE FROM classes WHERE source_id = ?", [source])
    graph.con.execute("DELETE FROM relations WHERE source_id = ?", [source])
    taken = {r[0] for r in graph.sql(
        "SELECT code FROM classes UNION SELECT code FROM relations")}

    class_codes: dict[str, int] = {}
    for c in onto.classes.values():
        code = stable_code(f"{slug}|{c.name}", taken)
        taken.add(code)
        class_codes[c.name] = code
        graph.con.execute(
            "INSERT INTO classes(code, name, source_id, source_table,"
            " key_column, provenance, time_column) VALUES (?,?,?,?,?,?,?)",
            [code, c.name, source, c.table, c.key, c.provenance,
             c.time_column])

    relation_codes: dict[str, int] = {}
    for r in onto.relations.values():
        code = stable_code(f"{slug}|{r.domain}.{r.name}", taken)
        taken.add(code)
        relation_codes[r.name] = code
        graph.con.execute(
            "INSERT INTO relations(code, name, domain, range, source_id,"
            " provenance, confidence) VALUES (?,?,?,?,?,?,?)",
            [code, r.name, r.domain, r.range, source, r.provenance,
             r.confidence])
    return class_codes, relation_codes


# ------------------------------------------------------------ materialise
def _origin_kind(origin: str) -> tuple[str, str]:
    """(TYPE clause, extension to install) for a database origin."""
    low = (origin or "").lower()
    if low.startswith(("postgres://", "postgresql://")):
        return "TYPE postgres, ", "postgres"
    if low.startswith("mysql://"):
        return "TYPE mysql, ", "mysql"
    if low.endswith((".db", ".sqlite", ".sqlite3")):
        return "TYPE sqlite, ", "sqlite"
    return "", ""


def _materialise(graph, schema: Schema, source: str, slug: str,
                 say=lambda _: None) -> None:
    """Copy every source table into the graph.

    File sources are read through the reader recorded by `connect`; database
    sources are attached read-only just long enough to copy and then detached.
    After this the graph owns its data, which is what makes the second process
    work without rebuilding.
    """
    _drop_prefix(graph, f"{SRC}_{slug}__")
    # The row-numbered copies of keyless tables are rebuilt from these, so
    # they go too: reading a stale one would re-number from old rows.
    _drop_prefix(graph, f"keyed_{slug}__")

    if schema.readers:
        for table, reader in schema.readers.items():
            t = time.monotonic()
            dest = _dest(slug, table)
            query = reader.strip()
            # A file reader is a table function (`read_csv(...)`); an RDF
            # reader is a full query (`WITH ... SELECT`), which is valid after
            # AS but not after FROM.
            if query.upper().startswith(("WITH", "SELECT")):
                statement = f"CREATE TABLE {dest} AS {query}"
            else:
                statement = f"CREATE TABLE {dest} AS SELECT * FROM {query}"
            try:
                graph.con.execute(statement)
            except Exception as exc:              # noqa: BLE001 - per table
                raise RuntimeError(
                    f"could not materialise {table!r} from the reader: {exc}"
                ) from exc
            say(f"    loaded {table:<34} {time.monotonic() - t:5.1f}s")
        return

    origin = schema.origin
    if not origin:
        return                                  # caller made tables visible

    alias = f"att_{slug}"
    if graph.one("SELECT count(*) FROM duckdb_databases() "
                 "WHERE database_name = ?", [alias]):
        graph.con.execute(f"DETACH {qi(alias)}")
    kind, ext = _origin_kind(origin)
    if ext:
        graph.con.execute(f"INSTALL {ext}; LOAD {ext}")
    graph.con.execute(
        f"ATTACH '{_esc(origin)}' AS {qi(alias)} ({kind}READ_ONLY)")
    try:
        for table in schema.tables:
            t = time.monotonic()
            graph.con.execute(
                f"CREATE TABLE {_dest(slug, table.name)} AS "
                f"SELECT * FROM {qi(alias)}.{qi(table.name)}")
            say(f"    copied {table.name:<34} {time.monotonic() - t:5.1f}s")
    finally:
        graph.con.execute(f"DETACH {qi(alias)}")


def _materialise_keys(graph, schema: Schema, onto: Ontology, source: str,
                      slug: str, say=lambda _: None) -> None:
    """Give keyless tables a real, stored row number.

    A table with no unique column still has to become nodes AND be the source
    of edges. Computing `row_number()` separately in each query is wrong twice
    over: the column does not exist in the raw table at all, and two
    row_number() calls are not guaranteed to produce the same order, so ids
    could silently drift between the nodes and the edges that point at them.

    Storing it once removes both problems, and makes the ids stable across
    rebuilds as a side effect.
    """
    for cls in onto.classes.values():
        if not cls.key_is_synthetic:
            continue
        src = _ref(graph, schema, cls.table, source, slug)
        dest = _keyed(slug, cls.table)
        graph.con.execute(f"DROP TABLE IF EXISTS {dest}")
        graph.con.execute(
            f"CREATE TABLE {dest} AS SELECT *, "
            f"CAST(row_number() OVER () AS VARCHAR) AS __row FROM {src}")
        say(f"    numbered rows of {cls.table} (it has no key of its own)")


# ---------------------------------------------------------------- naming
def source_name(schema: Schema, source: str = "") -> str:
    return source or schema.name


def table_ref(graph, schema: Schema, table: str, source: str = "") -> str:
    """How to address a source table in SQL, whatever kind of source it is.

    Every table is materialised by `build`; the keyless rewrite is preferred
    when it exists. Anything that wants to read source rows — the builder, the
    metric compiler, the row lookup — asks here rather than assuming a shape.
    """
    src = source_name(schema, source)
    return _ref(graph, schema, table, src, source_slug(src))


def _ref(graph, schema: Schema, table: str, source: str, slug: str) -> str:
    keyed = f"keyed_{slug}__{table}"
    if _table_exists(graph, keyed):
        return qi(keyed)
    dest = f"{SRC}_{slug}__{table}"
    if _table_exists(graph, dest):
        return qi(dest)
    # Before a build, or for a source whose build failed, name the table the
    # build would create; the caller gets a clear "table not found" instead of
    # a silent empty answer.
    return qi(dest)


def _raw_ref(graph, schema: Schema, table: str, source: str = "") -> str:
    return table_ref(graph, schema, table, source)


# ---------------------------------------------------------------- nodes
def _part_filter(part: tuple | None, key_sql: str) -> str:
    """` AND <row is in chunk i of n>` - splits one big table across cores.
    The same key always lands in the same chunk, so de-duplication holds."""
    if not part:
        return ""
    n, i = part
    return f" AND abs(hashtext(CAST({key_sql} AS VARCHAR)) % {int(n)}) = {int(i)}"


def _nodes(graph, schema: Schema, cls, code: int, source: str, slug: str,
           echo: bool, nodes_t: str = "nodes", part: tuple | None = None) -> int:
    """One node per row. Columns that are not keys or links become props, so
    the node carries enough to be readable without re-reading the source.
    """
    tbl = _ref(graph, schema, cls.table, source, slug)

    # _materialise_keys has already stored a __row column for a keyless table,
    # so both this query and the edge query below read the same values.
    if cls.key_is_synthetic:
        key = qi("__row")
    elif len(cls.key_columns) > 1:
        # A composite key is one identity spread over several columns, joined
        # with a separator that cannot appear in a value.
        parts = f" || '{KEY_SEP}' || ".join(
            f"coalesce(CAST({qi(c)} AS VARCHAR), '')" for c in cls.key_columns)
        key = f"({parts})"
    else:
        key = qi(cls.key)

    prop_cols = list(cls.measures) + list(cls.dimensions)
    if cls.time_column:
        prop_cols.append(cls.time_column)
    props = ("to_json({" +
             ", ".join(f"{ql(c)}: {qi(c)}" for c in prop_cols) + "})") \
        if prop_cols else "CAST(NULL AS JSON)"

    # No check against existing nodes: _build cleared this source first and
    # row_number() keeps one row per key. The old anti-join against EVERY node
    # in the graph (other sources included) ran DuckDB out of memory in a
    # shared graph, and ON CONFLICT probes the index row by row.
    sql = f"""
    INSERT INTO nodes (id, class, nkey, source_id, props)
    SELECT {_node_id(code, source, 'q.k')}, {code}, q.k, {ql(source)}, q.p
    FROM (
        SELECT CAST({key} AS VARCHAR) AS k, {props} AS p,
               row_number() OVER (PARTITION BY CAST({key} AS VARCHAR)) AS rn
        FROM {tbl}
    ) q
    WHERE q.rn = 1 AND q.k IS NOT NULL AND q.k <> ''"""
    from knowledge_graph.store import backend
    if backend() == "postgres":
        # No window sort over every row: the (source_id, class, nkey) unique
        # index keeps the first row per key, which is what rn = 1 did.
        sql = f"""
    INSERT INTO {nodes_t} (id, class, nkey, source_id, props)
    SELECT {_node_id(code, source, 'q.k')}, {code}, q.k, {ql(source)}, q.p
    FROM (SELECT CAST({key} AS VARCHAR) AS k, {props} AS p FROM {tbl}) q
    WHERE q.k IS NOT NULL AND q.k <> ''{_part_filter(part, 'q.k')}
    ON CONFLICT DO NOTHING"""
    if echo:
        print(sql)
    if backend() == "postgres":
        # The insert reports its own row count; counting the whole nodes
        # table before and after is a full scan of every source's nodes.
        return int(graph.one(sql) or 0)
    before = graph.one("SELECT count(*) FROM nodes") or 0
    graph.con.execute(sql)
    return (graph.one("SELECT count(*) FROM nodes") or 0) - before


# ---------------------------------------------------------------- edges
def _edges(graph, schema: Schema, onto: Ontology, rel, code: int,
           class_codes: dict, source: str, slug: str,
           echo: bool, nodes_t: str = "nodes", edges_t: str = "edges",
           findings: list | None = None, part: tuple | None = None) -> tuple[int, int]:
    src_cls = onto.classes[rel.domain]
    dst_cls = onto.classes[rel.range]
    tbl = _ref(graph, schema, src_cls.table, source, slug)

    # The row's own time, if it has one. Without it the edge is open-ended,
    # which is the honest encoding of "true, but we do not know since when".
    # An edge with no date is valid for all time, which is '-infinity', not
    # NULL. NULL would say "unknown" and then fail the primary key; a sentinel
    # like 1970-01-01 would claim the link STARTED then, which is an invented
    # fact. -infinity reads correctly in every point-in-time query.
    tcol = src_cls.time_column
    forever = "'-infinity'::TIMESTAMP"
    vfrom = (f"coalesce(TRY_CAST({qi(tcol)} AS TIMESTAMP), {forever})"
             if tcol else forever)

    if src_cls.key_is_synthetic:
        src_key = f"CAST({qi('__row')} AS VARCHAR)"
    elif len(src_cls.key_columns) > 1:
        parts = f" || '{KEY_SEP}' || ".join(
            f"coalesce(CAST({qi(c)} AS VARCHAR), '')"
            for c in src_cls.key_columns)
        src_key = f"({parts})"
    else:
        src_key = f"CAST({qi(src_cls.key)} AS VARCHAR)"
    dst_key = f"CAST({qi(rel.column)} AS VARCHAR)"

    # Note the joins: ON n.nkey = ..., never ON n.id = node_id(...).
    # DISTINCT, not an anti-join against all edges: this source's edges were
    # cleared at the start of the build; only repeats within the source
    # itself (a duplicated row) can collide, and DISTINCT removes those.
    sql = f"""
    INSERT INTO {edges_t} (src, rel, dst, source_id, valid_from, valid_to)
    SELECT DISTINCT a.id, {code}, b.id, {ql(source)}, q.vf, CAST(NULL AS TIMESTAMP)
    FROM (
        SELECT {src_key} AS sk, {dst_key} AS dk, {vfrom} AS vf
        FROM {tbl}
        WHERE {dst_key} IS NOT NULL{_part_filter(part, src_key)}
    ) q
    JOIN {nodes_t} a ON a.source_id = {ql(source)}
                AND a.class = {class_codes[rel.domain]}
                AND a.nkey = q.sk
    JOIN {nodes_t} b ON b.source_id = {ql(source)}
                AND b.class = {class_codes[rel.range]}
                AND b.nkey = q.dk"""
    if echo:
        print(sql)

    from knowledge_graph.store import backend
    if backend() == "postgres":
        made = int(graph.one(sql) or 0)        # the insert's own row count
    else:
        before = graph.one("SELECT count(*) FROM edges") or 0
        graph.con.execute(sql)
        made = (graph.one("SELECT count(*) FROM edges") or 0) - before

    # Rows whose link points at something absent. Counted, never discarded:
    # "412 orders reference a customer that does not exist" is a fact worth
    # reporting, and losing it is how data quality problems stay invisible.
    missed = graph.one(f"""
        SELECT count(*) FROM (
            SELECT {dst_key} AS dk FROM {tbl} WHERE {dst_key} IS NOT NULL{_part_filter(part, src_key)}
        ) q
        LEFT JOIN {nodes_t} b ON b.source_id = {ql(source)}
                         AND b.class = {class_codes[rel.range]}
                         AND b.nkey = q.dk
        WHERE b.id IS NULL""") or 0
    if missed:
        row = [rel.name, source,
               f'{{"rows": {missed}, "relation": "{rel.name}", '
               f'"points_at": "{rel.range}", "source": "{_esc_json(source)}"}}']
        if findings is not None:
            findings.append(("orphan_reference", 2, *row))   # written at the swap
        else:
            graph.con.execute(
                "INSERT INTO findings(rule, severity, subject, source_id, detail) "
                "VALUES ('orphan_reference', 2, ?, ?, ?)", row)
    return made, missed


def _class_code(graph, source: str, name: str) -> int:
    return graph.one(
        "SELECT code FROM classes WHERE source_id = ? AND name = ?",
        [source, name]) or 0


def _triple_edges(graph, schema: Schema, onto, source: str, slug: str,
                  class_codes: dict, relation_codes: dict,
                  echo: bool, nodes_t: str = "nodes", edges_t: str = "edges",
                  findings: list | None = None) -> tuple[int, int]:
    """Turn a triples table (head, relation, tail) into typed Entity edges.

    The generic edge builder needs a target column on the source row; a triple
    row has the relation in a column instead. This pass resolves head/tail to
    Entity nodes once, then inserts one edge per predicate code.
    """
    spec = schema.triples or {}
    entity_cls = onto.class_for_table(spec.get("entities", ""))
    if entity_cls is None:
        return 0, 0
    entity_code = class_codes.get(entity_cls.name)
    if entity_code is None:
        return 0, 0
    triples_ref = _ref(graph, schema, spec["triples"], source, slug)
    relations_ref = _ref(graph, schema, spec["relations"], source, slug)

    graph.con.execute("DROP TABLE IF EXISTS triple_stage")
    graph.con.execute(f"""
        CREATE TEMP TABLE triple_stage AS
        SELECT DISTINCT h.id AS src, t.id AS dst,
               CAST(rel.name AS VARCHAR) AS relname
        FROM {triples_ref} q
        JOIN {relations_ref} rel
          ON CAST(rel.id AS VARCHAR) = CAST(q.relation AS VARCHAR)
        JOIN {nodes_t} h ON h.source_id = ? AND h.class = ?
                    AND h.nkey = CAST(q.head AS VARCHAR)
        JOIN {nodes_t} t ON t.source_id = ? AND t.class = ?
                    AND t.nkey = CAST(q.tail AS VARCHAR)""",
        [source, entity_code, source, entity_code])

    # One insert for every predicate. The source's edges were cleared at the
    # start of this build and triple_stage is DISTINCT, so no duplicate can
    # exist; the old per-predicate anti-join against ALL edges in the graph
    # (other sources included) ran out of memory in a shared graph.
    codes = [(rel.source_name or rel.name, relation_codes[rel.name])
             for rel in onto.relations.values() if getattr(rel, "custom", False)]
    made = 0
    if codes:
        graph.con.execute("DROP TABLE IF EXISTS triple_codes")
        graph.con.execute("CREATE TEMP TABLE triple_codes (relname VARCHAR, code INTEGER)")
        graph.con.executemany("INSERT INTO triple_codes VALUES (?, ?)", codes)
        before = graph.one(f"SELECT count(*) FROM {edges_t} WHERE source_id = ?", [source]) or 0
        graph.con.execute(f"""
            INSERT INTO {edges_t}(src, rel, dst, source_id, valid_from, valid_to)
            SELECT DISTINCT s.src, c.code, s.dst, ?, '-infinity'::TIMESTAMP, CAST(NULL AS TIMESTAMP)
            FROM triple_stage s JOIN triple_codes c ON c.relname = s.relname""",
            [source])
        made = (graph.one(f"SELECT count(*) FROM {edges_t} WHERE source_id = ?",
                          [source]) or 0) - before
        graph.con.execute("DROP TABLE IF EXISTS triple_codes")

    # Rows that could not become an edge: unknown relation id, missing head or
    # tail node. Counted once, never silently dropped.
    missed = graph.one(f"""
        SELECT count(*) FROM {triples_ref} q
        LEFT JOIN {relations_ref} rel
          ON CAST(rel.id AS VARCHAR) = CAST(q.relation AS VARCHAR)
        LEFT JOIN {nodes_t} h ON h.source_id = ? AND h.class = ?
                         AND h.nkey = CAST(q.head AS VARCHAR)
        LEFT JOIN {nodes_t} t ON t.source_id = ? AND t.class = ?
                         AND t.nkey = CAST(q.tail AS VARCHAR)
        WHERE q.head IS NULL OR q.tail IS NULL OR q.relation IS NULL
           OR rel.id IS NULL OR h.id IS NULL OR t.id IS NULL""",
        [source, entity_code, source, entity_code]) or 0
    graph.con.execute("DROP TABLE IF EXISTS triple_stage")
    if missed:
        detail = f'{{"rows": {missed}, "relation": "triples"}}'
        if findings is not None:
            findings.append(("orphan_reference", 2, "triples", source, detail))
        else:
            graph.con.execute(
                "INSERT INTO findings(rule, severity, subject, source_id, detail)"
                " VALUES ('orphan_reference', 2, 'triples', ?, ?)", [source, detail])
    return made, missed


# ------------------------------------------------------------ read back
def source_rows(graph, schema: Schema, table: str, limit: int = 50,
                source: str = "") -> tuple[list[str], list[tuple]]:
    """A sample of the ACTUAL rows behind a table.

    Counts and hashed ids are abstractions. Showing the real row is what turns
    "1,550,922 things" from a claim into something a person can check.
    """
    src = source_name(schema, source)
    ref = _ref(graph, schema, table, src, source_slug(src))
    cols, rows = graph.query_with_columns(
        f"SELECT * FROM {ref} LIMIT {int(limit)}")
    return [c for c in cols if c != "__row"], \
           [tuple(v for c, v in zip(cols, r) if c != "__row") for r in rows]


def row_for(graph, schema: Schema, onto: Ontology, cls_name: str, key: str,
            source: str = "") -> dict:
    """The one source row a node came from, as {column: value}."""
    cls = onto.classes.get(cls_name)
    if cls is None:
        return {}
    src = source_name(schema, source)
    ref = _ref(graph, schema, cls.table, src, source_slug(src))
    if cls.key_is_synthetic:
        key_expr = qi("__row")
    elif len(cls.key_columns) > 1:
        key_expr = "(" + f" || '{KEY_SEP}' || ".join(
            f"coalesce(CAST({qi(c)} AS VARCHAR), '')"
            for c in cls.key_columns) + ")"
    else:
        key_expr = f"CAST({qi(cls.key)} AS VARCHAR)"
    cols, rows = graph.query_with_columns(
        f"SELECT * FROM {ref} WHERE {key_expr} = ? LIMIT 1", [str(key)])
    if not rows:
        return {}
    return {name: value for name, value in zip(cols, rows[0])
            if name != "__row"}


# ---------------------------------------------------------------- helpers
def qi(name: str) -> str:
    """Quote an identifier. Real exports have columns called `order`,
    `select`, and `it's_here`; unquoted or naively quoted, each one is a
    parser error rather than a column."""
    return '"' + str(name).replace('"', '""') + '"'


def ql(value: str) -> str:
    """Quote a string literal, doubling any embedded apostrophe."""
    return "'" + str(value).replace("'", "''") + "'"


def _node_id(code: int, source: str, key_expr: str) -> str:
    prefix = ql(f"{code}:{source}:")
    return (f"(md5_number_lower({prefix} || {key_expr}) "
            f"% 4611686018427387904)::BIGINT")


def _esc(value: str) -> str:
    return str(value).replace("'", "''")


def _esc_json(value: str) -> str:
    return (str(value).replace("\\", "\\\\").replace('"', '\\"')
            .replace("\n", " "))
