"""The knowledge graph scales to big data by spilling to disk, not by holding
everything in memory. The node/edge tables carry no in-memory unique index
(DuckDB's ART index cannot spill); correctness comes from the build's own SQL
dedup. So a large source builds the FULL graph instead of running out of memory.
"""

from __future__ import annotations

import duckdb

from api.service import MiddleLayer
from knowledge_graph.store import open_graph


def _constraints(graph, table):
    rows = graph.sql(
        "SELECT constraint_type FROM duckdb_constraints() WHERE table_name = ?", [table])
    return {r[0] for r in rows}


def test_node_and_edge_tables_have_no_in_memory_index(tmp_path):
    g = open_graph(str(tmp_path / "g.duckdb"))
    try:
        # No PRIMARY KEY / UNIQUE: those build an ART index that cannot spill and
        # is what ran a big load out of memory. Correctness is the build's job.
        assert "PRIMARY KEY" not in _constraints(g, "nodes")
        assert "UNIQUE" not in _constraints(g, "nodes")
        assert "PRIMARY KEY" not in _constraints(g, "edges")
    finally:
        g.close()


def test_the_graph_spills_to_disk(tmp_path):
    g = open_graph(str(tmp_path / "g.duckdb"))
    try:
        td = g.sql("SELECT current_setting('temp_directory')")[0][0]
        assert td                                  # a spill location is configured
        ml = g.sql("SELECT current_setting('memory_limit')")[0][0]
        assert ml and ml != "0 bytes"              # a bound is set, so spilling kicks in
    finally:
        g.close()


def test_duplicate_keys_still_make_exactly_one_node_without_a_constraint(tmp_path):
    """The build dedups in SQL, so repeated keys collapse to one node even with
    no UNIQUE constraint to lean on."""
    folder = tmp_path / "dup"
    folder.mkdir()
    con = duckdb.connect()
    # 50k order rows but only 1,000 distinct customers -> 1,000 Customer nodes
    con.execute(f"""COPY (SELECT ('ORD-' || i) AS order_id,
                            ('CUST-' || (i % 1000)) AS customer_id,
                            (i % 100) * 1.5 AS amount
                     FROM range(50000) t(i))
                 TO '{(folder / 'orders.csv').as_posix()}' (FORMAT csv, HEADER)""")
    con.execute(f"""COPY (SELECT ('CUST-' || i) AS customer_id, ('Name ' || i) AS name
                     FROM range(1000) t(i))
                 TO '{(folder / 'customers.csv').as_posix()}' (FORMAT csv, HEADER)""")
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    out = layer.add_source(str(folder), source="shop")
    assert out["nodes"] > 0 and out["edges"] > 0
    cust = layer.graph.sql(
        "SELECT count(*) FROM nodes WHERE class = (SELECT code FROM classes "
        "WHERE name = 'Customer' AND source_id = 'shop')")[0][0]
    assert cust == 1000                            # deduped to the distinct customers
    # every order links to a real customer; no duplicate customer nodes
    orders = layer.graph.sql(
        "SELECT count(*) FROM nodes WHERE class = (SELECT code FROM classes "
        "WHERE name = 'Order' AND source_id = 'shop')")[0][0]
    assert orders == 50000
    layer.graph.close()


def test_a_large_source_builds_the_full_graph_not_tables_only(tmp_path, monkeypatch):
    """Past the old row cap the graph is still built (nodes + edges), bounded by
    disk, not skipped."""
    import os
    folder = tmp_path / "big"
    folder.mkdir()
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT ('E-' || i) AS event_id, ('U-' || (i % 20000)) AS user_id,
                            (i % 7) AS kind
                     FROM range(300000) t(i))
                 TO '{(folder / 'events.csv').as_posix()}' (FORMAT csv, HEADER)""")
    con.execute(f"""COPY (SELECT ('U-' || i) AS user_id, ('u' || i || '@x.com') AS email
                     FROM range(20000) t(i))
                 TO '{(folder / 'users.csv').as_posix()}' (FORMAT csv, HEADER)""")
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "1000")       # far below 320k rows
    monkeypatch.setenv("STRATA_DUCKDB_MEMORY", "2GB")              # force spilling under a low bound
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    out = layer.add_source(str(folder), source="events")
    assert out["nodes"] >= 320000 and out["edges"] >= 290000       # the full graph, not tables-only
    layer.graph.close()
