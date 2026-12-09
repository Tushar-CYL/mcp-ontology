"""A graph source above STRATA_GRAPH_BUILD_MAX_ROWS is loaded as tables only:
no nodes/edges (whose unique indexes must fit in memory), the ontology still
comes out, and a restart does not reload it."""

from __future__ import annotations

from api.service import MiddleLayer
from knowledge_graph.build import is_tables_only
from ontology import simple
from tests.integration.test_graph_ontology import write_cskg


def test_big_graph_sources_skip_the_graph_rows_but_keep_the_ontology(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "100")        # the fixture has ~300 rows
    folder = write_cskg(tmp_path / "cskg")
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    lines = []
    out = layer.add_source(str(folder), source="kg", progress=lines.append)
    assert out["nodes"] == 0 and out["edges"] == 0
    assert any("tables only" in w for w in out["warnings"])
    assert is_tables_only(layer.graph, "kg")
    assert "kg" in layer.graph.source_ids()
    # The ontology works from the tables alone.
    oid = simple.create_and_build(layer, "KG", ["kg"])["ontology"]
    v = simple.view(layer.graph, oid)
    assert {"Method", "Task", "Metric"} <= {t["name"] for t in v["things"]}
    assert v["summary"]["links"] >= 4
    # A second start finds it current: no second copy of the tables.
    lines.clear()
    layer2 = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer2.add_source(str(folder), source="kg", progress=lines.append)
    assert any("already up to date" in line for line in lines)


def test_small_graph_sources_still_build_the_graph(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "1000000")
    folder = write_cskg(tmp_path / "cskg")
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    out = layer.add_source(str(folder), source="kg")
    assert out["nodes"] > 0 and out["edges"] > 0
    assert not is_tables_only(layer.graph, "kg")


def test_an_ordinary_source_under_the_cap_builds_the_full_graph(tmp_path, monkeypatch):
    from tests.integration.simple_fixtures import make_iot
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "10000000")
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    out = layer.add_source(str(make_iot(tmp_path / "iot")), source="iot")
    assert out["nodes"] > 0 and out["edges"] > 0


def test_a_huge_ordinary_source_goes_tables_only_by_row_count(tmp_path, monkeypatch):
    """Any source (not just graph files) past the row cap skips the graph rows,
    so a huge relational load does not attempt a doomed, memory-heavy build."""
    from tests.integration.simple_fixtures import make_iot
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "10")        # make_iot has far more rows
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    out = layer.add_source(str(make_iot(tmp_path / "iot")), source="iot")
    assert out["nodes"] == 0 and out["edges"] == 0
    assert is_tables_only(layer.graph, "iot")
    assert any("tables only" in w for w in out["warnings"])
    # the ontology still builds from the tables
    oid = simple.create_and_build(layer, "IoT", ["iot"])["ontology"]
    assert simple.view(layer.graph, oid)["things"]


def test_an_out_of_memory_build_falls_back_to_tables_only(tmp_path, monkeypatch):
    """If the graph build runs out of memory anyway, the source is loaded as
    tables only instead of failing, so huge data still produces a usable result."""
    from tests.integration.simple_fixtures import make_iot
    import api.service as svc
    monkeypatch.setenv("STRATA_GRAPH_BUILD_MAX_ROWS", "100000000")   # would normally build the graph
    calls = {"n": 0}
    real_build = svc.build

    def boom(*a, **k):
        calls["n"] += 1
        raise MemoryError("failed to pin block of size 256.0 KiB")
    monkeypatch.setattr(svc, "build", boom)
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    lines = []
    out = layer.add_source(str(make_iot(tmp_path / "iot")), source="iot", progress=lines.append)
    assert calls["n"] == 1                                   # it tried the graph build once
    assert out["nodes"] == 0 and out["edges"] == 0 and is_tables_only(layer.graph, "iot")
    assert any("too large" in w.lower() or "tables only" in w.lower() for w in out["warnings"])
    assert any("memory" in line.lower() for line in lines)
    # and the ontology works
    oid = simple.create_and_build(layer, "IoT", ["iot"])["ontology"]
    assert simple.view(layer.graph, oid)["things"]
