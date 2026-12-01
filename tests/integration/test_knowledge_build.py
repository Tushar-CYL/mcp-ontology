"""Wiring the reference repository into the build: when an ontology is built
with a repository, a thing the repository recognises takes the approved industry
definition and is marked 'standard' knowledge, not an AI guess. Without a
repository, nothing is tagged standard, so other domains are never mislabelled."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from knowledge import repository as kr
from ontology import simple


def _make_cpg(path):
    """A tiny CPG-shaped source: a few of the concepts the repository knows."""
    db = sqlite3.connect(path)
    db.executescript("""
        create table supplier(supplier_id integer primary key, supplier_name text,
                              country text);
        create table ingredient(ingredient_id integer primary key, ingredient_name text,
                               supplier_id integer references supplier(supplier_id));
        create table product(product_id integer primary key, product_name text);
        create table formula(formula_id integer primary key, formula_code text,
                            product_id integer references product(product_id));
    """)
    db.executemany("insert into supplier values(?,?,?)",
                   [(i, f"Supplier {i}", "IN") for i in range(1, 21)])
    db.executemany("insert into ingredient values(?,?,?)",
                   [(i, f"Ingredient {i}", i % 20 + 1) for i in range(1, 101)])
    db.executemany("insert into product values(?,?)", [(i, f"Product {i}") for i in range(1, 51)])
    db.executemany("insert into formula values(?,?,?)",
                   [(i, f"F{i}", i % 50 + 1) for i in range(1, 81)])
    db.commit(); db.close()
    return path


@pytest.fixture
def layer_cpg(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_make_cpg(tmp_path / "cpg.db")), source="cpg")
    return layer


def _things(layer, oid):
    return {t["name"]: t for t in simple.view(layer.graph, oid)["things"]}


def test_a_repository_build_tags_known_things_standard_with_the_approved_definition(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"],
                                  repository="cpg_personal_care")["ontology"]
    things = _things(layer_cpg, oid)
    repo = kr.load("cpg_personal_care")
    for name in ("Supplier", "Ingredient", "Product", "Formula"):
        t = things[name]
        assert t["by"] == "standard", (name, t["by"])
        assert t["description"] == repo.match(name).definition
    # at least one real industry definition landed (not the generic fallback)
    assert "recipe" in things["Formula"]["description"].lower()


def test_without_a_repository_nothing_is_tagged_standard(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG plain", ["cpg"])["ontology"]
    things = _things(layer_cpg, oid)
    assert all(t["by"] != "standard" for t in things.values())
    # the generic fallback description is used, not an industry definition
    assert "records in" in things["Formula"]["description"]


def test_a_persons_edit_is_never_overwritten_by_the_standard(layer_cpg):
    oid = simple.create_and_build(layer_cpg, "CPG", ["cpg"],
                                  repository="cpg_personal_care")["ontology"]
    key = _things(layer_cpg, oid)["Product"]["key"]
    simple.edit_thing(layer_cpg, oid, key, by="asha", description="Our own product meaning.")
    simple.build(layer_cpg, oid)                              # rebuild keeps the repository
    t = _things(layer_cpg, oid)["Product"]
    assert t["by"] == "you" and t["description"] == "Our own product meaning."


def test_repositories_endpoint_lists_the_cpg_foundation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api.server import create_app
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        r = c.get("/api/knowledge/repositories")
        assert r.status_code == 200
        repos = {x["name"]: x for x in r.json()["repositories"]}
        cpg = repos["cpg_personal_care"]
        assert cpg["domain"] == "CPG" and cpg["subdomain"] == "Formulation Development"
        assert cpg["concepts"] >= 17 and cpg["version"] >= 1
