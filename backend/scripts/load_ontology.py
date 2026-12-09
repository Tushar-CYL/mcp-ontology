"""ETL the CPG ontology into Postgres (relational classes + the AGE graph).

Source: the governed reference concepts (``knowledge.repository``) for the
business meaning, and ``analytics.*`` for the real record counts and columns.
Target:
  * ``ontology.ontology_class``    one row per concept (label, description,
                                   source table, record count);
  * ``ontology.ontology_property`` the concept's columns;
  * ``ontology.ontology_synonym``  the concept's synonyms;
  * AGE graph ``strata_kg``        a Concept node per class and an edge per
                                   relationship (belongs_to, contains, …).

Idempotent: it clears the 'cpg' ontology rows and the Concept subgraph, then
reloads. Run: ``python -m backend.scripts.load_ontology``.
"""

from __future__ import annotations

from backend.app import kgstore
from backend.app.db.engine import connect

ONTOLOGY_ID = "cpg"
REPO = "cpg_personal_care"


def _analytics_count(con, table: str) -> int:
    try:
        row = con.execute(f"SELECT count(*) AS n FROM analytics.{table}").fetchone()
        return int(row["n"])
    except Exception:  # noqa: BLE001 - table may not exist
        return 0


def _columns(con, table: str) -> list[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'analytics' AND table_name = %s ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [r["column_name"] for r in rows]


def load() -> dict:
    from knowledge.repository import load as load_repo

    concepts = load_repo(REPO).all()
    classes = props = syns = edges = 0
    with connect() as con:
        # relational: clear and reload the 'cpg' ontology
        con.execute("DELETE FROM ontology.ontology_synonym WHERE class_id IN "
                    "(SELECT id FROM ontology.ontology_class WHERE ontology_id = %s)", [ONTOLOGY_ID])
        con.execute("DELETE FROM ontology.ontology_property WHERE class_id IN "
                    "(SELECT id FROM ontology.ontology_class WHERE ontology_id = %s)", [ONTOLOGY_ID])
        con.execute("DELETE FROM ontology.ontology_class WHERE ontology_id = %s", [ONTOLOGY_ID])
        for c in concepts:
            table = c.id.split(".")[-1]
            count = _analytics_count(con, table)
            con.execute(
                "INSERT INTO ontology.ontology_class "
                "(id, tenant_id, ontology_id, label, description, source_table, record_count) "
                "VALUES (%s, 'default', %s, %s, %s, %s, %s)",
                [c.id, ONTOLOGY_ID, c.term, c.definition, f"analytics.{table}", count],
            )
            classes += 1
            for col in _columns(con, table):
                con.execute(
                    "INSERT INTO ontology.ontology_property (id, tenant_id, class_id, label, column_name, meaning) "
                    "VALUES (%s, 'default', %s, %s, %s, %s)",
                    [f"{c.id}:{col}", c.id, col.replace("_", " ").title(), col, ""],
                )
                props += 1
            for syn in c.synonyms:
                con.execute(
                    "INSERT INTO ontology.ontology_synonym (tenant_id, class_id, synonym) "
                    "VALUES ('default', %s, %s)", [c.id, syn])
                syns += 1
        con.commit()

        # graph: rebuild the Concept subgraph (AGE on Postgres, tables on DuckDB)
        kgstore.clear_source(con, ONTOLOGY_ID)
        by_id = {c.id: c for c in concepts}
        kgstore.add_concepts(con, ONTOLOGY_ID, [(c.id, c.term) for c in concepts])
        relations = [(c.id, rel["target"], str(rel.get("predicate") or "related_to"))
                     for c in concepts for rel in c.relationships if rel.get("target") in by_id]
        kgstore.add_relations(con, ONTOLOGY_ID, relations)
        edges = len(relations)
        con.commit()
    return {"classes": classes, "properties": props, "synonyms": syns, "edges": edges}


if __name__ == "__main__":
    print(load())
