"""The concept graph the backend keeps per data source: a Concept per table and
``references`` edges between them, in two ordinary tables
(``graph.concept_node`` / ``graph.concept_edge``)."""

from __future__ import annotations


def clear_source(con, source: str) -> None:
    """Forget this source's subgraph."""
    con.execute("DELETE FROM graph.concept_edge WHERE source = %s", [source])
    con.execute("DELETE FROM graph.concept_node WHERE source = %s", [source])


def add_concepts(con, source: str, items: list[tuple[str, str]]) -> None:
    """``(cid, name)`` pairs: one Concept each."""
    for cid, name in items:
        con.execute("INSERT INTO graph.concept_node (cid, name, source) VALUES (%s, %s, %s) "
                    "ON CONFLICT (cid) DO UPDATE SET name = EXCLUDED.name, source = EXCLUDED.source",
                    [cid, name, source])


def add_relations(con, source: str, items: list[tuple[str, str, str]]) -> None:
    """``(from_cid, to_cid, predicate)`` triples."""
    for a, b, predicate in items:
        con.execute("INSERT INTO graph.concept_edge (from_cid, to_cid, predicate, source) "
                    "VALUES (%s, %s, %s, %s)", [a, b, predicate, source])


def edges(con, source: str) -> list[tuple[str, str, str]]:
    """``(from_name, to_name, predicate)`` for every relation inside ``source``."""
    rows = con.execute(
        "SELECT a.name AS a, b.name AS b, e.predicate AS p FROM graph.concept_edge e "
        "JOIN graph.concept_node a ON a.cid = e.from_cid JOIN graph.concept_node b ON b.cid = e.to_cid "
        "WHERE e.source = %s ORDER BY a.name, b.name", [source]).fetchall()
    return [(r["a"], r["b"], r["p"]) for r in rows]
