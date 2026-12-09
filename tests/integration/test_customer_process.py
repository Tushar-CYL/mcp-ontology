"""Customer process notes/uploads: persist, override industry Process, remap Data."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from knowledge import customer_process as cp
from ontology import simple

NOTES = """
1. Formula lock: R&D signs off before pilot.
QC release | batch release | Batches need QA sign-off.
"""


def _make_cpg(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table supplier(supplier_id integer primary key, supplier_name text);
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
        create table batch(batch_id integer primary key, batch_code text,
                          product_id integer references product(product_id));
    """)
    db.executemany("insert into supplier values(?,?)", [(i, f"S{i}") for i in range(1, 6)])
    db.executemany("insert into product values(?,?)", [(i, f"P{i}") for i in range(1, 11)])
    db.executemany("insert into formula values(?,?,?)",
                   [(i, f"F{i}", i % 10 + 1) for i in range(1, 16)])
    db.executemany("insert into batch values(?,?,?)",
                   [(i, f"B{i}", i % 10 + 1) for i in range(1, 21)])
    db.commit(); db.close()
    return path


@pytest.fixture
def layer_cpg(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_make_cpg(tmp_path / "cpg.db")), source="cpg")
    return layer


def test_build_stores_and_remaps_customer_process(layer_cpg, tmp_path):
    proc = tmp_path / "ops.md"
    proc.write_text("Source materials: Buy from approved vendors.\n", encoding="utf-8")
    out = simple.create_and_build(
        layer_cpg, "CPG proc", ["cpg"],
        repository="cpg",
        customer_process=NOTES,
        process_paths=[str(proc)],
    )
    oid = out["ontology"]
    assert out["summary"].get("process", {}).get("linked", 0) >= 1
    stored = cp.load_activities(layer_cpg.graph, oid)
    names = {a["name"] for a in stored}
    assert "Formula lock" in names and "QC release" in names and "Source materials" in names
    things = {t["name"]: t for t in simple.view(layer_cpg.graph, oid)["things"]}
    # Heuristic remap should attach at least Formula or Batch to a process stage
    linked = [t for t in things.values() if t.get("process_activity")]
    assert linked, things


def test_industry_process_preview_http(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api.server import create_app
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as client:
        for industry, n in (("cpg", 8), ("pharma", 9), ("retail", 8)):
            r = client.get(f"/api/knowledge/industries/{industry}/process")
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["industry"] == industry
            assert len(body["activities"]) == n
            assert body["activities"][0]["name"]
        assert client.get("/api/knowledge/industries/aerospace/process").status_code == 404
