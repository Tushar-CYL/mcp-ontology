"""The one-time DuckDB → Postgres migration keeps everything: build an
ontology on DuckDB, migrate the file, reopen it on Postgres and get the same
knowledge graph back."""

from __future__ import annotations

import os
import sqlite3

import psycopg
import pytest

TEST_PG = "postgresql://postgres:postgres@127.0.0.1:5434/strata_test"


def _make(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table customer(customer_id integer primary key, name text, segment text);
        create table sale(sale_id integer primary key, amount real, status text,
                          customer_id integer references customer(customer_id));
    """)
    db.executemany("insert into customer values(?,?,?)",
                   [(i, f"C{i}", ["SMB", "Ent"][i % 2]) for i in range(1, 31)])
    db.executemany("insert into sale values(?,?,?,?)",
                   [(i, 10.5 * i, ["open", "paid"][i % 2], i % 30 + 1) for i in range(1, 91)]
                   + [(500, 1.0, "open", 999)])          # one orphan
    db.commit(); db.close()
    return path


def test_migration_keeps_the_graph(tmp_path, monkeypatch):
    from api.service import MiddleLayer
    from knowledge_graph import explore as kg
    from knowledge_graph import validate as kgv
    from ontology import simple
    from scripts.migrate_duckdb_to_postgres import migrate

    gfile = tmp_path / "g.duckdb"
    monkeypatch.setenv("STRATA_GRAPH_BACKEND", "duckdb")
    layer = MiddleLayer(str(gfile))
    layer.add_source(str(_make(tmp_path / "shop.db")), source="shop")
    oid = simple.create_and_build(layer, "Shop", ["shop"], client=None)["ontology"]
    before = kg.overview(layer, oid)["summary"]
    v_before = kgv.validate_graph(layer, oid)["summary"]
    layer.graph.close()

    schema = "g_migrate_test"
    monkeypatch.setenv("STRATA_GRAPH_PG", TEST_PG)
    try:
        report = migrate(gfile, schema)
        assert report["ok"], [t for t in report["tables"] if not t["ok"]]
        # Only the user's own work is copied; the graph is rebuilt from files.
        assert "nodes" in report["skipped"] and "edges" in report["skipped"]
        assert any(t["table"] == "sources" for t in report["tables"])

        monkeypatch.setenv("STRATA_GRAPH_BACKEND", "postgres")
        monkeypatch.setenv("STRATA_GRAPH_SCHEMA", schema)
        pg_layer = MiddleLayer(str(gfile))
        try:
            # What the server's background start does: reopen every source.
            for s in pg_layer.graph.sources():
                pg_layer.add_source(s["origin"], source=s["source_id"])
            after = kg.overview(pg_layer, oid)["summary"]
            v_after = kgv.validate_graph(pg_layer, oid)["summary"]
        finally:
            pg_layer.graph.close()
        assert after == before
        assert v_after["unresolved_references"] == v_before["unresolved_references"] == 1
    finally:
        with psycopg.connect(TEST_PG, autocommit=True) as c:
            c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_a_source_recorded_as_built_but_missing_its_tables_is_rebuilt(tmp_path):
    """The user's case: a stopped migration left `build_info` saying "built"
    while the source's tables were never copied. Building a new ontology on
    that source must rebuild it, not fail with 'relation does not exist'."""
    from api.service import MiddleLayer
    from ontology import simple

    gfile = tmp_path / "g.duckdb"
    origin = str(_make(tmp_path / "shop.db"))
    layer = MiddleLayer(str(gfile))
    layer.add_source(origin, source="shop")
    # Simulate the half-copy: drop the data tables, keep the build record.
    for (t,) in layer.graph.sql("SELECT table_name FROM duckdb_tables()"):
        if t.startswith("src_shop__"):
            layer.graph.con.execute(f'DROP TABLE "{t}"')
    layer.graph.close()

    layer = MiddleLayer(str(gfile))             # a restart
    try:
        layer.add_source(origin, source="shop")
        oid = simple.create_and_build(layer, "Shop again", ["shop"], client=None)["ontology"]
        assert simple.view(layer.graph, oid)["things"]
    finally:
        layer.graph.close()
