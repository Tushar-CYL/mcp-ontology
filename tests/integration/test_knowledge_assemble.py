"""Three-layer assembly: combine a built Data ontology with the retrieved
Domain + Process knowledge, and tag every concept with its layer, provenance,
review status, typed relationships and a match classification. The proposal is
structurally valid and nothing is written to the store."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from knowledge import assemble, retrieve
from ontology import simple

REPO = "cpg_personal_care"
GLOSSARY = "Formula (recipe): Our locked master recipe, signed off at stage-gate."


def _make_cpg(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table supplier(supplier_id integer primary key, supplier_name text, country text);
        create table ingredient(ingredient_id integer primary key, ingredient_name text,
                               supplier_id integer references supplier(supplier_id));
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
    """)
    db.executemany("insert into supplier values(?,?,?)", [(i, f"Supplier {i}", "IN") for i in range(1, 21)])
    db.executemany("insert into ingredient values(?,?,?)",
                   [(i, f"Ingredient {i}", i % 20 + 1) for i in range(1, 101)])
    db.executemany("insert into product values(?,?)", [(i, f"Product {i}") for i in range(1, 51)])
    db.executemany("insert into formula values(?,?,?)", [(i, f"F{i}", i % 50 + 1) for i in range(1, 81)])
    db.commit(); db.close()
    return path


@pytest.fixture
def layer_cpg(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_make_cpg(tmp_path / "cpg.db")), source="cpg")
    return layer


def _assemble(layer, oid):
    view = simple.view(layer.graph, oid)
    got = retrieve.retrieve(layer.graph, REPO)
    return assemble.assemble(layer.graph, view, got)


def test_standard_things_are_tagged_domain_and_approved_existing(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"], repository=REPO)["ontology"]
    doc = _assemble(layer_cpg, oid)
    byname = {c["label"]: c for c in doc["concepts"]}
    product = byname["Product"]
    assert product["ontology_layer"] == "DOMAIN"
    assert product["classification"] == "approved_existing"
    assert "PLATFORM_REFERENCE" in product["provenance"] and "TECHNICAL_SCHEMA" in product["provenance"]
    assert product["in_data"] is True and product["records"] > 0
    assert assemble.validate(doc)["ok"], assemble.validate(doc)["errors"]


def test_concepts_absent_from_the_data_are_unresolved(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"], repository=REPO)["ontology"]
    doc = _assemble(layer_cpg, oid)
    byid = {c["id"]: c for c in doc["concepts"]}
    # the data has no batch / claim / plant tables
    assert byid["cpg.batch"]["classification"] == "unresolved"
    assert byid["cpg.batch"]["in_data"] is False
    assert byid["cpg.claim"]["ontology_layer"] == "DOMAIN"


def test_a_customer_meaning_that_differs_is_a_conflict(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"], repository=REPO,
                                  customer_glossary=GLOSSARY)["ontology"]
    doc = _assemble(layer_cpg, oid)
    formula = next(c for c in doc["concepts"] if c["label"] == "Formula")
    assert formula["by"] == "customer"
    assert formula["classification"] == "conflict"
    assert formula["standard_definition"] and formula["definition"] != formula["standard_definition"]


def test_an_ai_named_match_is_a_possible_match(layer_cpg):
    # built WITHOUT the repository: meanings are engine/ai guesses, not standard
    oid = simple.create_and_build(layer_cpg, "CPG plain", ["cpg"])["ontology"]
    doc = _assemble(layer_cpg, oid)
    product = next(c for c in doc["concepts"] if c["label"].lower() == "product")
    assert product["classification"] in ("possible_match", "ai_inferred")
    assert product["ontology_layer"] == "DOMAIN"        # it still matched a known concept


def test_process_layer_is_present_and_grounded(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"], repository=REPO)["ontology"]
    doc = _assemble(layer_cpg, oid)
    formulate = next(a for a in doc["process"] if a["id"] == "proc.formulate")
    assert formulate["ontology_layer"] == "PROCESS"
    # Formulation produces Formula, which is in the data, so it is grounded
    assert "cpg.formula" in formulate["grounded_in_data"] and formulate["in_data"] is True
    # Launch produces Product (in data) too; a batch-only activity would not be grounded
    assert any(a["grounded_in_data"] for a in doc["process"])


def test_summary_counts_layers_and_grounding(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"], repository=REPO)["ontology"]
    doc = _assemble(layer_cpg, oid)
    s = doc["summary"]
    assert s["by_layer"]["DOMAIN"] >= 4 and s["by_layer"]["PROCESS"] == 9
    assert s["domain_concepts"] == 17
    assert 0 < s["domain_grounded"] <= 17
    assert s["grounded_pct"] is not None


def test_validate_catches_a_broken_proposal():
    bad = {"concepts": [{"id": "x", "label": "", "ontology_layer": "NOPE",
                         "classification": "huh", "provenance": []}], "process": []}
    out = assemble.validate(bad)
    assert out["ok"] is False
    assert any("layer" in e for e in out["errors"])
    assert any("classification" in e for e in out["errors"])
    assert any("provenance" in e for e in out["errors"])
