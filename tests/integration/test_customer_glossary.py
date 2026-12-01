"""Customer business knowledge: a glossary the organisation uploads. Its
definitions override the generic industry ones (a company's own meaning wins),
but never a person's edit. Customer terms are stored per ontology, never mixed
into the shared platform repository."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from knowledge import customer as kc
from ontology import simple

GLOSSARY = """
# Our R&D glossary
Formula (recipe, base formula): Our master cosmetic recipe, locked after stage-gate sign-off.
Supplier | vendor, raw material partner | An approved partner on our qualified supplier list.
Product: A finished good we ship to retail, identified by our internal SKU.
"""


def _make_cpg(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table supplier(supplier_id integer primary key, supplier_name text);
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
    """)
    db.executemany("insert into supplier values(?,?)", [(i, f"Supplier {i}") for i in range(1, 11)])
    db.executemany("insert into product values(?,?)", [(i, f"Product {i}") for i in range(1, 31)])
    db.executemany("insert into formula values(?,?,?)",
                   [(i, f"F{i}", i % 30 + 1) for i in range(1, 41)])
    db.commit(); db.close()
    return path


@pytest.fixture
def layer_cpg(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_make_cpg(tmp_path / "cpg.db")), source="cpg")
    return layer


def _things(layer, oid):
    return {t["name"]: t for t in simple.view(layer.graph, oid)["things"]}


# ---------------------------------------------------------------- parsing
def test_glossary_parses_every_supported_line_format():
    terms = {t["term"]: t for t in kc.parse_glossary(GLOSSARY)}
    assert set(terms) == {"Formula", "Supplier", "Product"}
    assert "recipe" in terms["Formula"]["synonyms"]
    assert terms["Supplier"]["synonyms"] == ["vendor", "raw material partner"]
    assert terms["Product"]["definition"].startswith("A finished good")
    # comments and blank lines are ignored; hyphenated words survive
    assert all(t["definition"] for t in terms.values())


# ---------------------------------------------------------------- the build
def test_customer_definitions_win_over_the_industry_standard(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"],
                                  repository="cpg_personal_care",
                                  customer_glossary=GLOSSARY)["ontology"]
    things = _things(layer_cpg, oid)
    for name in ("Formula", "Supplier", "Product"):
        assert things[name]["by"] == "customer", (name, things[name]["by"])
    assert "stage-gate" in things["Formula"]["description"]       # the customer's words, not the standard
    assert things["Formula"]["description"] != \
        __import__("knowledge").repository.load().match("Formula").definition


def test_without_a_glossary_the_standard_still_applies(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG std", ["cpg"],
                                  repository="cpg_personal_care")["ontology"]
    assert _things(layer_cpg, oid)["Formula"]["by"] == "standard"


def test_a_persons_edit_beats_the_customer_glossary(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"],
                                  repository="cpg_personal_care",
                                  customer_glossary=GLOSSARY)["ontology"]
    key = _things(layer_cpg, oid)["Product"]["key"]
    simple.edit_thing(layer_cpg, oid, key, by="asha", description="A person's own meaning.")
    simple.build(layer_cpg, oid)
    t = _things(layer_cpg, oid)["Product"]
    assert t["by"] == "you" and t["description"] == "A person's own meaning."


def test_glossary_is_stored_per_ontology_and_replaceable(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"],
                                  customer_glossary=GLOSSARY)["ontology"]
    g = layer_cpg.graph
    assert len(kc.load(g, oid).all()) == 3
    kc.store(g, oid, kc.parse_glossary("Supplier: Just one term now."), by="you")
    gl = kc.load(g, oid)
    assert len(gl.all()) == 1 and gl.match("Supplier")["definition"] == "Just one term now."
