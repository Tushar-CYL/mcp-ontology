"""Build an ontology automatically from a loaded source's Postgres schema.

For a source ``S`` loaded into schema ``src_S`` this writes, scoped by
``ontology_id = S``:

* ``ontology.ontology_class``    one per table (label, source table, row count);
* ``ontology.ontology_property`` one per column;
* AGE ``strata_kg`` nodes/edges — a Concept per table (tagged ``source = S``) and
  a ``references`` edge for every ``<other>_id`` column that points at another
  table (foreign-key inference by naming).

Keyed by source and tagged on the graph, so several sources coexist and a
source can be dropped cleanly.
"""

from __future__ import annotations

from backend.app import kgstore
from backend.app.db.engine import connect
from backend.app.ingest.source_loader import schema_name


def _title(name: str) -> str:
    return " ".join(w.capitalize() for w in name.replace("_", " ").split())


def _tables(con, schema: str) -> dict[str, list[str]]:
    rows = con.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = %s ORDER BY table_name, ordinal_position", [schema]).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["table_name"], []).append(r["column_name"])
    return out


def _fk_target(column: str, tables: set[str]) -> str | None:
    """A column like ``customer_id`` points at table ``customer`` (or its plural)."""
    if not column.endswith("_id"):
        return None
    base = column[:-3]
    for cand in (base, base + "s", base.rstrip("s"), base + "es"):
        if cand in tables:
            return cand
    return None


def build_ontology(source: str) -> dict:
    schema = schema_name(source)
    classes = props = edges = 0
    with connect() as con:
        tables = _tables(con, schema)
        if not tables:
            raise ValueError(f"source {source!r} has no loaded tables in {schema}")
        names = set(tables)

        # relational: clear and rebuild this source's classes
        con.execute("DELETE FROM ontology.ontology_property WHERE class_id IN "
                    "(SELECT id FROM ontology.ontology_class WHERE ontology_id = %s)", [source])
        con.execute("DELETE FROM ontology.ontology_class WHERE ontology_id = %s", [source])
        for table, cols in tables.items():
            cid = f"{source}:{table}"
            count = con.execute(f'SELECT count(*) AS n FROM "{schema}"."{table}"').fetchone()["n"]
            con.execute(
                "INSERT INTO ontology.ontology_class "
                "(id, tenant_id, ontology_id, label, description, source_table, record_count) "
                "VALUES (%s, 'default', %s, %s, %s, %s, %s)",
                [cid, source, _title(table), f"Records from {table}.",
                 f"{schema}.{table}", int(count)])
            classes += 1
            for col in cols:
                con.execute(
                    "INSERT INTO ontology.ontology_property (id, tenant_id, class_id, label, column_name, meaning) "
                    "VALUES (%s, 'default', %s, %s, %s, %s)",
                    [f"{cid}:{col}", cid, _title(col), col, ""])
                props += 1
        con.commit()

        # graph: rebuild this source's subgraph (AGE on Postgres, tables on DuckDB)
        kgstore.clear_source(con, source)
        kgstore.add_concepts(con, source, [(f"{source}:{t}", _title(t)) for t in tables])
        pairs = []
        for table, cols in tables.items():
            for col in cols:
                target = _fk_target(col, names)
                if target and target != table:
                    pairs.append((f"{source}:{table}", f"{source}:{target}", "references"))
        kgstore.add_relations(con, source, pairs)
        edges = len(pairs)
        con.commit()
    return {"source": source, "classes": classes, "properties": props, "edges": edges}
