"""Scope-aware retrieval: pick a scope, get only its trusted Domain + Process
knowledge, and (optionally) narrow it to what the data actually shows."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import domain, process, retrieve


@pytest.fixture
def graph(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb")).graph


def test_scopes_describe_the_cpg_foundation(graph):
    domain.seed(graph)
    process.seed(graph)
    scopes = {s["repo"]: s for s in retrieve.scopes(graph)}
    cpg = scopes["cpg_personal_care"]
    assert cpg["industry"] == "CPG"
    assert cpg["subdomain"] == "Formulation Development"
    assert cpg["domain"] == "Personal Care"
    assert cpg["seeded"] is True
    assert cpg["domain_concepts"] == 17 and cpg["process_activities"] == 9


def test_retrieve_returns_trusted_knowledge_and_the_flow(graph):
    out = retrieve.retrieve(graph, "cpg_personal_care")      # seeds on demand
    assert len(out["domain"]) == 17 and len(out["process"]) == 9
    assert out["flow"]["stages"][0]["id"] == "proc.brief"


def test_retrieve_excludes_drafts(graph):
    retrieve.retrieve(graph, "cpg_personal_care")            # seed
    domain.create(graph, "cpg_personal_care", "cpg.fragrance", term="Fragrance",
                  status="Draft")
    out = retrieve.retrieve(graph, "cpg_personal_care")
    assert all(c["id"] != "cpg.fragrance" for c in out["domain"])
    out_all = retrieve.retrieve(graph, "cpg_personal_care", trusted_only=False)
    assert any(c["id"] == "cpg.fragrance" for c in out_all["domain"])


def test_retrieve_narrows_to_what_the_data_shows(graph):
    out = retrieve.retrieve(graph, "cpg_personal_care",
                            relevant_to=["Product", "Formula", "Ingredient"])
    ids = {c["id"] for c in out["domain"]}
    assert ids == {"cpg.product", "cpg.formula", "cpg.ingredient"}
    # process activities that produce/use those concepts come along
    assert any(a["id"] == "proc.formulate" for a in out["process"])
    # one that touches none of them is dropped
    assert all(a["id"] != "proc.launch" or
               any(r["target"] in ids for r in a["relationships"])
               for a in out["process"])


def test_relevant_to_nothing_returns_no_knowledge(graph):
    out = retrieve.retrieve(graph, "cpg_personal_care", relevant_to=["Spaceship"])
    assert out["domain"] == [] and out["process"] == []
