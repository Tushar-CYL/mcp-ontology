"""Phase 13 — selecting an ontology auto-builds its metrics from its own graph
data. No upload, no form: picking the dataset is enough, and CPG (already in
Postgres) is left untouched."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from backend.app.db import duck
from backend.app.db.engine import connect
from backend.app.ingest.from_graph import ensure_metrics, has_metrics
from backend.app.ingest.source_loader import drop_source
from backend.app.reports.dynamic import requirements
from backend.app.supervisor.starters import starters
from ontology import simple


def _make_shop(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table customer(customer_id integer primary key, customer_name text, segment text);
        create table sale(sale_id integer primary key, amount text, status text,
                          customer_id integer references customer(customer_id));
    """)
    db.executemany("insert into customer values(?,?,?)",
                   [(i, f"Cust {i}", ["SMB", "Enterprise"][i % 2]) for i in range(1, 41)])
    db.executemany("insert into sale values(?,?,?,?)",
                   [(i, str(100 + i), ["open", "paid", "void"][i % 3], i % 40 + 1) for i in range(1, 121)])
    db.commit(); db.close()
    return path


@pytest.fixture
def built(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_make_shop(tmp_path / "shop.db")), source="shop")
    oid = simple.create_and_build(layer, "Shop", ["shop"], client=None)["ontology"]
    yield layer, oid
    try:
        drop_source(oid)
    except Exception:  # noqa: BLE001
        pass


def test_selecting_an_ontology_builds_its_metrics(built):
    layer, oid = built
    assert has_metrics(oid) is False            # nothing in Postgres yet
    assert ensure_metrics(layer, oid) is True   # selection builds it
    assert has_metrics(oid) is True

    reqs = requirements(oid)
    titles = " ".join(m["title"] for m in reqs["metrics"]).lower()
    assert "customer" in titles and "sale" in titles   # its OWN tables, not CPG's

    qs = starters(oid)
    assert qs and any("how many" in q.lower() for q in qs)


def test_second_select_is_cached(built):
    layer, oid = built
    assert ensure_metrics(layer, oid) is True    # first build
    assert ensure_metrics(layer, oid) is False   # already has metrics → no rebuild


def test_cpg_is_left_untouched():
    from backend.app.ingest.from_graph import ensure_metrics as ensure
    # CPG already has metrics, so ensure never rebuilds it
    assert ensure(None, "cpg") is False
    assert has_metrics("cpg") is True


def test_concurrent_selects_build_once_without_error(built):
    """Chat starters + report modal open together: two builds must not collide."""
    import threading
    from backend.app.ingest.from_graph import build_error
    layer, oid = built
    results, errs = [], []

    def go():
        try:
            results.append(ensure_metrics(layer, oid))
        except Exception as exc:  # noqa: BLE001
            errs.append(exc)

    threads = [threading.Thread(target=go) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errs and build_error(oid) is None
    assert results.count(True) == 1           # exactly one real build
    assert has_metrics(oid)


@pytest.mark.skipif(duck.enabled(), reason="views over the graph need Postgres; DuckDB copies the rows")
def test_on_postgres_the_metrics_read_the_graph_through_views(tmp_path, monkeypatch):
    """Graph and metrics in one Postgres database: no second copy of the data."""
    from backend.app.config import database_url
    from backend.app.ingest.from_graph import materialize
    monkeypatch.setenv("STRATA_GRAPH_BACKEND", "postgres")
    monkeypatch.setenv("STRATA_GRAPH_PG", database_url())
    layer = MiddleLayer(None)                 # throw-away graph schema
    oid = None
    try:
        layer.add_source(str(_make_shop(tmp_path / "shop.db")), source="shop")
        oid = simple.create_and_build(layer, "Shop View", ["shop"], client=None)["ontology"]
        info = materialize(layer, oid)
        assert info["mode"] == "views" and info["metrics"] >= 2
        with connect() as con:
            kinds = {r["table_type"] for r in con.execute(
                "SELECT table_type FROM information_schema.tables WHERE table_schema = %s",
                ["src_" + oid.replace("-", "_")]).fetchall()}
        assert kinds == {"VIEW"}                  # views, not copied tables
        assert len(requirements(oid)["metrics"]) >= 2
    finally:
        if oid:
            drop_source(oid)
        layer.graph.close()
