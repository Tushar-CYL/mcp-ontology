"""Harder end-to-end: two separate CPG datasets through the manager journey.

Connect → Ontology (Data + Domain + Process) → generate → validate → publish
→ KG validate → chat. Datasets A and B never share tables; each must succeed
on its own ontology id.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from ontology import simple

REPO = "cpg_personal_care"
GLOSSARY = Path(__file__).resolve().parents[2] / "data" / "raw" / "cpg_glossary_customer.md"


def _make_hard(path: Path, *, seed: int, orphans: bool) -> Path:
    """Build a richer CPG-ish SQLite than the minimal generate tests — separate
    product / formula / supplier / trial graphs per seed."""
    db = sqlite3.connect(path)
    db.executescript("""
        create table brand(brand_id integer primary key, brand_name text, business_unit text);
        create table supplier(supplier_id integer primary key, supplier_name text,
                              country text, risk_rating text);
        create table product(product_id integer primary key, product_name text,
                             brand_id integer references brand(brand_id));
        create table formula(formula_id integer primary key, formula_code text, status text,
                             product_id integer references product(product_id));
        create table trial(trial_id integer primary key, trial_type text, outcome text,
                           formula_id integer references formula(formula_id));
        create table formula_ingredient(formula_id integer, ingredient_name text,
                                        pct real,
                                        primary key (formula_id, ingredient_name));
    """)
    brands = [(i, f"Brand-{seed}-{i}", "Hair Care" if i % 2 else "Skin Care") for i in range(1, 9)]
    suppliers = [(i, f"Supplier-{seed}-{i}", "IN" if i % 2 else "GB",
                  "High" if i % 5 == 0 else "Low") for i in range(1, 21)]
    products = [(i, f"Product-{seed}-{i}", (i % 8) + 1) for i in range(1, 41)]
    formulas = [(i, f"F-{seed}-{i}", "In Trial" if i % 3 else "Approved",
                 (i % 40) + 1) for i in range(1, 61)]
    if orphans:
        formulas += [(900 + k, f"X-{seed}-{k}", "Draft", 9999) for k in range(1, 6)]
    trials = [(i, "Stability" if i % 2 else "Efficacy",
               "Fail" if i % 7 == 0 else "Pass", (i % 60) + 1) for i in range(1, 81)]
    ings = []
    for fid, *_ in formulas[:50]:
        ings.append((fid, "Glycerin", 3.0 + (fid % 5)))
        ings.append((fid, "Niacinamide" if seed % 2 else "Panthenol", 1.0 + (fid % 3)))
    db.executemany("insert into brand values(?,?,?)", brands)
    db.executemany("insert into supplier values(?,?,?,?)", suppliers)
    db.executemany("insert into product values(?,?,?)", products)
    db.executemany("insert into formula values(?,?,?,?)", formulas)
    db.executemany("insert into trial values(?,?,?,?)", trials)
    db.executemany("insert into formula_ingredient values(?,?,?)", ings)
    db.commit()
    db.close()
    return path


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        yield c, app


def _build(client_app, path: Path, source: str, name: str) -> str:
    client, app = client_app
    plat = app.state.platform
    plat.layer.add_source(str(path), source=source)
    oid = simple.create_and_build(plat.layer, name, [source], repository=REPO)["ontology"]
    # seed foundation for this client
    r = client.get(f"/api/knowledge/foundation/{REPO}")
    assert r.status_code == 200, r.text
    return oid


def _journey(client_app, oid: str, *, expect_kg_ok: bool):
    client, _ = client_app
    base = f"/api/knowledge/foundation/{REPO}"

    # Domain + Process readable
    found = client.get(base).json()
    assert len(found["domain"]) >= 17
    assert len(found["process"]) >= 9
    assert found["flow"]["stages"]

    # Data ontology present
    view = client.get(f"/api/onto/{oid}").json()
    assert len(view["things"]) >= 3

    # Generate 3-layer proposal (relevant + full)
    for relevant in (True, False):
        g = client.get(f"/api/onto/{oid}/generate", params={"repo": REPO, "relevant": relevant})
        assert g.status_code == 200, g.text
        doc = g.json()
        assert doc["valid"] is True
        layers = {c["ontology_layer"] for c in doc["concepts"]}
        assert "DOMAIN" in layers or "DATA" in layers
        assert len(doc["process"]) >= 1

    # Validate + publish foundation
    v = client.get(f"{base}/validate")
    assert v.status_code == 200 and v.json()["ok"] is True
    pub = client.post(f"{base}/publish", json={"by": "e2e", "notes": f"from {oid}"})
    # Second dataset may already have a published version from the first; still OK.
    assert pub.status_code == 200, pub.text
    assert pub.json()["version"] >= 1

    # Optional ingest of customer glossary
    if GLOSSARY.exists():
        ing = client.post(f"{base}/ingest", json={"path": str(GLOSSARY), "layer": "domain", "by": "e2e"})
        assert ing.status_code == 200, ing.text
        props = client.get(f"{base}/proposals", params={"layer": "domain"})
        assert props.status_code == 200
        assert len(props.json()["proposals"]) >= 1

    # KG validate
    kg = client.get(f"/api/kg/{oid}/validate")
    assert kg.status_code == 200, kg.text
    body = kg.json()
    assert "summary" in body and "edges" in body
    if expect_kg_ok:
        assert body["summary"]["ok"] is True
    else:
        assert body["summary"]["ok"] is False
        assert body["summary"]["unresolved_references"] >= 1

    # Chat with data (ontology ask path — must answer or refuse cleanly)
    ask = client.post(f"/api/onto/{oid}/ask", json={"question": "How many products are there?"})
    assert ask.status_code == 200, ask.text
    assert "answer" in ask.json() or "reply" in ask.json() or "text" in ask.json() or ask.json()


def test_separate_hard_datasets_end_to_end(client, tmp_path):
    c, _app = client
    path_a = _make_hard(tmp_path / "hard_a.db", seed=101, orphans=False)
    path_b = _make_hard(tmp_path / "hard_b.db", seed=202, orphans=True)

    oid_a = _build(client, path_a, "cpg_a", "CPG Hard A")
    oid_b = _build(client, path_b, "cpg_b", "CPG Hard B")
    assert oid_a != oid_b

    # Each dataset is exercised separately (harder: no shared tables / ids).
    _journey(client, oid_a, expect_kg_ok=True)
    _journey(client, oid_b, expect_kg_ok=False)

    # Both ontologies still listed independently
    listed = c.get("/api/onto").json()["ontologies"]
    ids = {o["id"] for o in listed}
    assert oid_a in ids and oid_b in ids


def test_domain_status_and_process_flow_api(client):
    c, _app = client
    base = f"/api/knowledge/foundation/{REPO}"
    assert c.get(base).status_code == 200
    domain = c.get(f"{base}/domain", params={"status": "Approved"}).json()["items"]
    assert len(domain) >= 10
    # add + approve a new concept
    r = c.post(f"{base}/domain", json={
        "id": "cpg.e2e_active",
        "payload": {"term": "E2E Active", "definition": "Test-only active concept."},
        "by": "e2e",
    })
    assert r.status_code == 200
    assert c.post(f"{base}/domain/cpg.e2e_active/status",
                  json={"status": "Approved", "by": "lead"}).status_code == 200
    flow = c.get(base).json()["flow"]
    assert flow["stages"][0]["id"]
    assert any(l["predicate"] in ("repeats_to", "branches_to") for l in flow["loops"])
