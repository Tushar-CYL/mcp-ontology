"""The scope selector and domain-aware three-layer generation over HTTP."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from ontology import simple

REPO = "cpg_personal_care"


def _make_cpg(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table supplier(supplier_id integer primary key, supplier_name text, country text);
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
    """)
    db.executemany("insert into supplier values(?,?,?)", [(i, f"Supplier {i}", "IN") for i in range(1, 21)])
    db.executemany("insert into product values(?,?)", [(i, f"Product {i}") for i in range(1, 51)])
    db.executemany("insert into formula values(?,?,?)", [(i, f"F{i}", i % 50 + 1) for i in range(1, 81)])
    db.commit(); db.close()
    return path


@pytest.fixture
def client_onto(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        plat = app.state.platform
        plat.layer.add_source(str(_make_cpg(tmp_path / "cpg.db")), source="cpg")
        oid = simple.create_and_build(plat.layer, "CPG", ["cpg"], repository=REPO)["ontology"]
        yield c, oid


def test_scopes_endpoint_lists_the_cpg_foundation(client_onto):
    client, _ = client_onto
    r = client.get("/api/knowledge/scopes")
    assert r.status_code == 200
    scopes = {s["repo"]: s for s in r.json()["scopes"]}
    assert scopes[REPO]["industry"] == "CPG"
    assert scopes[REPO]["subdomain"] == "Formulation Development"


def test_generate_returns_a_valid_three_layer_proposal(client_onto):
    client, oid = client_onto
    r = client.get(f"/api/onto/{oid}/generate", params={"repo": REPO})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["valid"] is True and doc["errors"] == []
    layers = {c["ontology_layer"] for c in doc["concepts"]} | {"PROCESS"}
    assert {"DOMAIN", "PROCESS"} <= layers
    product = next(c for c in doc["concepts"] if c["label"] == "Product")
    assert product["classification"] == "approved_existing"
    assert "PLATFORM_REFERENCE" in product["provenance"]
    assert doc["summary"]["domain_concepts"] == 17
    assert len(doc["process"]) == 9


def test_generate_relevant_narrows_to_the_data(client_onto):
    client, oid = client_onto
    r = client.get(f"/api/onto/{oid}/generate", params={"repo": REPO, "relevant": "true"})
    assert r.status_code == 200
    doc = r.json()
    # only concepts the data shows (product/formula/supplier) plus their grounding;
    # batch/claim/plant are not retrieved, so no 'unresolved' rows for them
    classes = {c["classification"] for c in doc["concepts"]}
    assert "unresolved" not in classes
    labels = {c["label"] for c in doc["concepts"]}
    assert {"Product", "Formula", "Supplier"} <= labels


def test_generate_on_a_missing_ontology_is_404(client_onto):
    client, _ = client_onto
    r = client.get("/api/onto/nope/generate", params={"repo": REPO})
    assert r.status_code == 404
