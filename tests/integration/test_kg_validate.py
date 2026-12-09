"""Knowledge-graph validation report: every edge joins real records, and
duplicate / unresolved identity is surfaced. Schema-level (declared FK) stays
distinct from record-level (rows that actually join)."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from knowledge_graph import validate as kgv
from ontology import simple


def _make_cpg(path, orphan=False):
    db = sqlite3.connect(path)
    db.executescript("""
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
    """)
    db.executemany("insert into product values(?,?)", [(i, f"Product {i}") for i in range(1, 31)])
    formulas = [(i, f"F{i}", i % 30 + 1) for i in range(1, 61)]
    if orphan:
        formulas += [(900 + k, f"X{k}", 9999) for k in range(5)]     # product 9999 does not exist
    db.executemany("insert into formula values(?,?,?)", formulas)
    db.commit(); db.close()
    return path


@pytest.fixture
def layer(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb"))


def _build(layer, path):
    layer.add_source(str(path), source="cpg")
    return simple.create_and_build(layer, "CPG", ["cpg"], client=None)["ontology"]


def test_a_clean_graph_is_sound(layer, tmp_path):
    oid = _build(layer, _make_cpg(tmp_path / "cpg.db"))
    report = kgv.validate_graph(layer, oid)
    assert report["summary"]["ok"] is True
    assert report["summary"]["edges"] >= 1
    assert report["summary"]["edges_sound"] == report["summary"]["edges"]
    assert report["summary"]["unresolved_references"] == 0
    assert report["issues"] == []


def test_every_edge_reports_schema_and_record_level(layer, tmp_path):
    oid = _build(layer, _make_cpg(tmp_path / "cpg.db"))
    report = kgv.validate_graph(layer, oid)
    edge = report["edges"][0]
    assert "declared" in edge                       # schema level
    assert "match_pct" in edge and "sound" in edge  # record level
    assert edge["match_pct"] == 100 and edge["sound"] is True


def test_orphan_edges_are_reported(layer, tmp_path):
    oid = _build(layer, _make_cpg(tmp_path / "cpg.db", orphan=True))
    report = kgv.validate_graph(layer, oid)
    assert report["summary"]["ok"] is False
    assert report["summary"]["edges_with_orphans"] >= 1
    assert report["summary"]["unresolved_references"] >= 5
    assert any(i["kind"] == "orphan_edge" for i in report["issues"])
    edge = next(e for e in report["edges"] if e["orphans"])
    assert edge["example_orphan"] is not None and edge["sound"] is False


# -- the identity checks, exercised directly on crafted tables ---------------- #
def _set(layer, name, rows):
    g = layer.graph
    with g.lock:
        g.con.execute(f'CREATE TABLE "{name}"(code VARCHAR, note VARCHAR)')
        g.con.executemany(f'INSERT INTO "{name}" VALUES (?, ?)', rows)
    return {"thing": "Product", "member": f"cpg.{name}", "ref": f'"{name}"',
            "key": "code", "key_cols": ["code"]}


def test_duplicate_identity_is_detected(layer):
    s = _set(layer, "dups", [("A", "x"), ("A", "y"), ("B", "z")])
    out = kgv._identity(layer.graph, s)
    assert out["unique"] is False
    assert out["duplicate_keys"] == 1 and out["duplicate_rows"] == 1
    assert out["example"]["key"] == "A" and out["example"]["count"] == 2


def test_unique_identity_passes(layer):
    s = _set(layer, "uniq", [("A", "x"), ("B", "y"), ("C", "z")])
    out = kgv._identity(layer.graph, s)
    assert out["unique"] is True and out["duplicate_keys"] == 0


def test_a_synthetic_row_key_is_not_identity_checked(layer):
    s = {"thing": "T", "member": "cpg.t", "ref": '"t"', "key": "__row", "key_cols": ["__row"]}
    assert kgv._identity(layer.graph, s) is None


def test_solve_resolves_orphan_edges_live(layer, tmp_path):
    from knowledge_graph.kg_resolve import resolve_steps
    oid = _build(layer, _make_cpg(tmp_path / "cpg.db", orphan=True))
    before = kgv.validate_graph(layer, oid)
    assert before["summary"]["ok"] is False and before["summary"]["unresolved_references"] >= 5

    steps = list(resolve_steps(layer, oid))
    assert steps[0]["type"] == "start" and steps[0]["issues"] >= 1
    assert any(s["type"] == "step" and s["status"] == "resolved" for s in steps)
    done = steps[-1]
    assert done["type"] == "done" and done["summary"]["ok"] is True

    after = kgv.validate_graph(layer, oid)
    assert after["summary"]["ok"] is True
    assert after["summary"]["unresolved_references"] == 0
    assert after["summary"]["resolved_references"] >= 5
    assert any(e.get("resolved") for e in after["edges"])


def test_resolve_endpoint_streams_steps(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api.server import create_app
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        plat = app.state.platform
        plat.layer.add_source(str(_make_cpg(tmp_path / "cpg.db", orphan=True)), source="cpg")
        oid = simple.create_and_build(plat.layer, "CPG", ["cpg"], client=None)["ontology"]
        with c.stream("POST", f"/api/kg/{oid}/resolve") as r:
            assert r.status_code == 200
            body = "".join(r.iter_text())
        assert '"type": "start"' in body and '"type": "done"' in body
        assert '"status": "resolved"' in body
        after = c.get(f"/api/kg/{oid}/validate").json()
        assert after["summary"]["ok"] is True


def test_validate_endpoint_over_http(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api.server import create_app
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        plat = app.state.platform
        plat.layer.add_source(str(_make_cpg(tmp_path / "cpg.db", orphan=True)), source="cpg")
        oid = simple.create_and_build(plat.layer, "CPG", ["cpg"], client=None)["ontology"]
        r = c.get(f"/api/kg/{oid}/validate")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["summary"]["ok"] is False
        assert body["summary"]["unresolved_references"] >= 5
        assert any(i["kind"] == "orphan_edge" for i in body["issues"])


def test_page_loads_in_parallel_without_busy_connection(layer, tmp_path):
    """The KG page fetches sample, globe and validate at once. They share one
    DuckDB connection, so nothing may touch it outside the graph lock."""
    import threading
    from knowledge_graph import explore as kg
    oid = _build(layer, _make_cpg(tmp_path / "cpg.db", orphan=True))
    errors = []

    def run(fn):
        try:
            for _ in range(5):
                fn()
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    jobs = [lambda: kg.sample(layer, oid), lambda: kg.globe(layer, oid),
            lambda: kgv.validate_graph(layer, oid)] * 2
    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors[:2]
