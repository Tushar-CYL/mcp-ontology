"""The concept graph the backend keeps per data source: a Concept per table and
``references`` edges between them.

Postgres keeps it in Apache AGE (``strata_kg``). The embedded database has no
AGE, so there it is two ordinary tables (``graph.concept_node`` /
``graph.concept_edge``). Callers use these four functions and never see which.
"""

from __future__ import annotations

import json

from backend.app.db import duck


def _q(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("'", "\\'")


def _cypher(cur, query: str) -> None:
    cur.execute("SELECT * FROM cypher('strata_kg', $$ " + query + " $$) AS (v agtype)")


def _age(con):
    con.execute("LOAD 'age'")
    con.execute('SET search_path = ag_catalog, "$user", public')
    return con.cursor()


def clear_source(con, source: str) -> None:
    """Forget this source's subgraph."""
    if duck.enabled():
        con.execute("DELETE FROM graph.concept_edge WHERE source = %s", [source])
        con.execute("DELETE FROM graph.concept_node WHERE source = %s", [source])
        return
    _cypher(_age(con), f"MATCH (a:Concept {{source:'{_q(source)}'}}) DETACH DELETE a")


def add_concepts(con, source: str, items: list[tuple[str, str]]) -> None:
    """``(cid, name)`` pairs: one Concept each."""
    if duck.enabled():
        for cid, name in items:
            con.execute("INSERT INTO graph.concept_node (cid, name, source) VALUES (%s, %s, %s) "
                        "ON CONFLICT (cid) DO UPDATE SET name = EXCLUDED.name, source = EXCLUDED.source",
                        [cid, name, source])
        return
    cur = _age(con)
    for cid, name in items:
        _cypher(cur, f"MERGE (a:Concept {{name:'{_q(name)}', cid:'{_q(cid)}', source:'{_q(source)}'}})")


def add_relations(con, source: str, items: list[tuple[str, str, str]]) -> None:
    """``(from_cid, to_cid, predicate)`` triples."""
    if duck.enabled():
        for a, b, predicate in items:
            con.execute("INSERT INTO graph.concept_edge (from_cid, to_cid, predicate, source) "
                        "VALUES (%s, %s, %s, %s)", [a, b, predicate, source])
        return
    cur = _age(con)
    for a, b, predicate in items:
        _cypher(cur, f"MATCH (a:Concept {{cid:'{_q(a)}'}}), (b:Concept {{cid:'{_q(b)}'}}) "
                     f"MERGE (a)-[:rel {{predicate:'{_q(predicate)}'}}]->(b)")


def _unq(value) -> str:
    """An AGE agtype scalar (e.g. ``'"Formula"'``) as a plain string."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:  # noqa: BLE001
            return value.strip('"')
    return str(value)


def edges(con, source: str) -> list[tuple[str, str, str]]:
    """``(from_name, to_name, predicate)`` for every relation inside ``source``."""
    if duck.enabled():
        rows = con.execute(
            "SELECT a.name AS a, b.name AS b, e.predicate AS p FROM graph.concept_edge e "
            "JOIN graph.concept_node a ON a.cid = e.from_cid JOIN graph.concept_node b ON b.cid = e.to_cid "
            "WHERE e.source = %s ORDER BY a.name, b.name", [source]).fetchall()
        return [(r["a"], r["b"], r["p"]) for r in rows]
    cur = _age(con)
    cur.execute("SELECT * FROM cypher('strata_kg', $$ "
                f"MATCH (a:Concept {{source:'{_q(source)}'}})-[r]->(b:Concept {{source:'{_q(source)}'}}) "
                "RETURN a.name, b.name, r.predicate $$) AS (a agtype, b agtype, p agtype)")
    return [(_unq(r["a"]), _unq(r["b"]), _unq(r["p"])) for r in cur.fetchall()]
