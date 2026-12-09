"""Load a shallow class graph into Apache AGE.

This is the schema graph (class --link--> class), not a full instance dump.
Instance counts stay in semantic.v_* . Traversals stay at one hop.

Usage:
    python -m backend.scripts.load_age_graph
"""

from __future__ import annotations

from backend.app.db.engine import connect

LINKS = (
    ("FormulaIngredient", "belongs_to", "ProductFormula"),
    ("FormulaIngredient", "belongs_to", "Ingredient"),
    ("ProductFormula", "belongs_to", "Product"),
    ("ProductionBatch", "belongs_to", "ProductFormula"),
    ("ProductionOrder", "belongs_to", "Product"),
)


def load() -> int:
    with connect() as con:
        con.execute("LOAD 'age'")
        con.execute('SET search_path = ag_catalog, "$user", public')
        for src, rel, dst in LINKS:
            query = (
                "SELECT * FROM cypher('strata_kg', $$ "
                f"MERGE (a:Class {{name: '{src}'}}) "
                f"MERGE (b:Class {{name: '{dst}'}}) "
                f"MERGE (a)-[:LINK {{name: '{rel}'}}]->(b) "
                "RETURN a.name $$) AS (name agtype)"
            )
            con.execute(query)
        con.commit()
    print(f"loaded {len(LINKS)} class links into graph strata_kg")
    return len(LINKS)


if __name__ == "__main__":
    load()
