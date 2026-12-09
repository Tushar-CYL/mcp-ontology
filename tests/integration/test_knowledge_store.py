"""The governed knowledge store: reusable Domain/Process knowledge with the
build-plan governance fields (layer, provenance list, approval status, version,
confidence) and typed, directional relationships. Edits re-open trusted items
rather than silently replacing them; re-seeding never clobbers a team's edit."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import store


@pytest.fixture
def graph(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb")).graph


# ---------------------------------------------------------------- create / read
def test_create_stores_the_governance_fields_as_separate_columns(graph):
    it = store.create(
        graph, "cpg", "DOMAIN", "cpg.product",
        payload={"term": "Product", "definition": "A sellable finished good."},
        provenance=["PLATFORM_REFERENCE", "CUSTOMER_PROVIDED"],
        relationships=[{"predicate": "belongs_to", "target": "cpg.brand",
                        "direction": "outgoing", "confidence": 0.9}],
        confidence=0.8, owner="Product Management", by="asha")
    assert it["ontology_layer"] == "DOMAIN"
    assert it["provenance"] == ["PLATFORM_REFERENCE", "CUSTOMER_PROVIDED"]
    assert it["approval_status"] == "Draft"
    assert it["version"] == 1
    assert it["confidence"] == 0.8
    assert it["created_by"] == "asha" and it["updated_by"] == "asha"
    rel = it["relationships"][0]
    assert rel["direction"] == "outgoing" and rel["confidence"] == 0.9


def test_relationship_defaults_direction_and_confidence(graph):
    it = store.create(graph, "cpg", "DOMAIN", "cpg.formula",
                      payload={"term": "Formula"},
                      relationships=[{"predicate": "contains", "target": "cpg.ingredient"}])
    rel = it["relationships"][0]
    assert rel["direction"] == "outgoing" and rel["confidence"] == 1.0


def test_create_rejects_bad_layer_provenance_and_relationship(graph):
    with pytest.raises(store.KnowledgeError):
        store.create(graph, "cpg", "NONSENSE", "x", payload={})
    with pytest.raises(store.KnowledgeError):
        store.create(graph, "cpg", "DOMAIN", "x", payload={}, provenance=["MADE_UP"])
    with pytest.raises(store.KnowledgeError):
        store.create(graph, "cpg", "DOMAIN", "x", payload={},
                     relationships=[{"predicate": "contains"}])  # no target


def test_create_twice_is_rejected(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"})
    with pytest.raises(store.KnowledgeError):
        store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"})


# ---------------------------------------------------------------- update / versioning
def test_update_merges_fields_and_bumps_version(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand",
                 payload={"term": "Brand", "definition": "old"}, by="asha")
    it = store.update(graph, "cpg", "DOMAIN", "cpg.brand", by="ravi",
                      payload={"definition": "A named range of products."})
    assert it["version"] == 2
    assert it["payload"]["term"] == "Brand"                 # kept
    assert it["payload"]["definition"] == "A named range of products."
    assert it["updated_by"] == "ravi" and it["created_by"] == "asha"


def test_editing_an_approved_item_reopens_it_for_review(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"},
                 status="Approved")
    it = store.update(graph, "cpg", "DOMAIN", "cpg.brand", by="ravi",
                      payload={"definition": "changed"})
    assert it["approval_status"] == "In Review"      # not silently replaced


def test_add_provenance_appends_without_dropping_sources(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"},
                 provenance=["PLATFORM_REFERENCE"])
    it = store.update(graph, "cpg", "DOMAIN", "cpg.brand", by="ravi",
                      add_provenance="CUSTOMER_PROVIDED")
    assert it["provenance"] == ["PLATFORM_REFERENCE", "CUSTOMER_PROVIDED"]


# ---------------------------------------------------------------- lifecycle
def test_status_follows_the_allowed_transitions(graph):
    store.create(graph, "cpg", "PROCESS", "act.formulate", payload={"name": "Formulate"})
    store.set_status(graph, "cpg", "PROCESS", "act.formulate", "In Review", by="asha")
    it = store.set_status(graph, "cpg", "PROCESS", "act.formulate", "Approved", by="lead")
    assert it["approval_status"] == "Approved"
    it = store.set_status(graph, "cpg", "PROCESS", "act.formulate", "Published", by="lead")
    assert it["approval_status"] == "Published"


def test_illegal_transition_is_rejected(graph):
    store.create(graph, "cpg", "PROCESS", "act.formulate", payload={"name": "Formulate"})
    with pytest.raises(store.KnowledgeError):
        store.set_status(graph, "cpg", "PROCESS", "act.formulate", "Published", by="asha")


# ---------------------------------------------------------------- list / search / delete
def test_items_filter_by_layer_and_status(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"}, status="Approved")
    store.create(graph, "cpg", "PROCESS", "act.formulate", payload={"name": "Formulate"})
    assert len(store.items(graph, repo="cpg")) == 2
    assert len(store.items(graph, repo="cpg", layer="DOMAIN")) == 1
    assert len(store.items(graph, repo="cpg", status="Approved")) == 1


def test_search_matches_payload_text(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.supplier",
                 payload={"term": "Supplier", "definition": "A qualified raw material vendor."})
    assert store.search(graph, "cpg", "qualified")[0]["id"] == "cpg.supplier"
    assert store.search(graph, "cpg", "nothing-here") == []


def test_delete_removes_and_audits(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={"term": "Brand"})
    assert store.delete(graph, "cpg", "DOMAIN", "cpg.brand", by="asha") is True
    assert store.get(graph, "cpg", "DOMAIN", "cpg.brand") is None
    assert store.delete(graph, "cpg", "DOMAIN", "cpg.brand") is False
    actions = [a["action"] for a in store.audit(graph, "cpg", cid="cpg.brand")]
    assert "created" in actions and "deleted" in actions


# ---------------------------------------------------------------- seeding
def test_seed_inserts_as_approved_and_skips_existing(graph):
    # A team already curated one concept before the seed runs.
    store.create(graph, "cpg", "DOMAIN", "cpg.brand",
                 payload={"term": "Brand", "definition": "our own words"}, by="asha")
    out = store.seed(graph, "cpg", "DOMAIN", "cpg_personal_care", [
        {"id": "cpg.brand", "term": "Brand", "definition": "platform words"},
        {"id": "cpg.category", "term": "Category", "definition": "A grouping."},
    ])
    assert out == {"added": 1, "skipped": 1, "total": 2}
    # the team's edit survived the re-seed
    assert store.get(graph, "cpg", "DOMAIN", "cpg.brand")["payload"]["definition"] == "our own words"
    seeded = store.get(graph, "cpg", "DOMAIN", "cpg.category")
    assert seeded["approval_status"] == "Approved"
    assert seeded["provenance"] == ["PLATFORM_REFERENCE"]


def test_repositories_reports_per_layer_counts(graph):
    store.create(graph, "cpg", "DOMAIN", "cpg.brand", payload={}, status="Approved")
    store.create(graph, "cpg", "PROCESS", "act.formulate", payload={})
    repos = {r["repo"]: r for r in store.repositories(graph)}
    assert repos["cpg"]["layers"]["DOMAIN"]["trusted"] == 1
    assert repos["cpg"]["layers"]["PROCESS"]["total"] == 1
