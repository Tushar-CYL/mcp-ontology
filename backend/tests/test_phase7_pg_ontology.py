"""Phase 7 — the ontology and knowledge-graph tools read Postgres (ontology.* +
the AGE graph), with no DuckDB layer bound. Proves the migration off DuckDB."""

from __future__ import annotations

import pytest

from backend.app import pg_ontology
from backend.app.mcp import context as ctx
from backend.app.mcp import kg_tools, ontology_tools


def test_postgres_has_the_loaded_ontology():
    assert pg_ontology.has_data("cpg") is True
    v = pg_ontology.view("cpg")
    assert len(v["things"]) == 17
    formula = next(t for t in v["things"] if t["name"] == "Formula")
    assert formula["records"] > 0 and formula["fields"]
    assert v["links"], "expected AGE relationship edges"


def test_ontology_view_uses_postgres_without_a_layer():
    # no layer is bound; the PG path must serve the view
    v = ctx.ontology_view()
    assert any(t["name"] == "Formula" for t in v["things"])


def test_resolve_concept_from_postgres():
    out = ontology_tools.resolve_concept("Formula")
    assert out["ok"] and out["data"]["label"] == "Formula"
    assert out["data"]["records"] > 0


def test_list_concepts_from_postgres():
    out = ontology_tools.list_concepts(limit=40)
    assert out["ok"] and int(out["data"]["count"]) >= 17


def test_kg_neighbors_from_age_graph():
    out = kg_tools.get_neighbors("Formula", depth=1)
    assert out["ok"]
    names = {n["id"] for n in out["data"]["nodes"]}
    # Formula relates to Product and Ingredient in the governed graph
    assert "Formula" in names and len(names) > 1


def test_kg_find_entity_from_postgres():
    out = kg_tools.find_entity("supplier")
    assert out["ok"] and out["data"]["canonical_name"]


def test_graph_rag_search_from_postgres():
    out = kg_tools.graph_rag_search("formula", k=5)
    assert out["ok"] and out["data"]["sources"]
