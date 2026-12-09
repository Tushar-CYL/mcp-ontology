"""The governed knowledge-foundation API: read, seed, add, edit, review and
approve the reusable Domain and Process layers over HTTP."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.server import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        yield c


REPO = "cpg_personal_care"
BASE = f"/api/knowledge/foundation/{REPO}"


def test_get_foundation_seeds_and_returns_both_layers_and_flow(client):
    r = client.get(BASE)
    assert r.status_code == 200
    body = r.json()
    assert len(body["domain"]) == 17
    assert len(body["process"]) == 9
    stages = [a["id"] for a in body["flow"]["stages"]]
    assert stages[0] == "proc.brief" and stages[-1] == "proc.launch"
    assert any(l["predicate"] == "repeats_to" for l in body["flow"]["loops"])


def test_filter_a_layer_by_status(client):
    client.get(BASE)                                   # seed
    r = client.get(f"{BASE}/domain", params={"status": "Approved"})
    assert r.status_code == 200 and len(r.json()["items"]) == 17
    r = client.get(f"{BASE}/domain", params={"status": "Draft"})
    assert r.json()["items"] == []


def test_add_edit_review_and_approve_a_concept(client):
    client.get(BASE)
    # add
    r = client.post(f"{BASE}/domain", json={
        "id": "cpg.fragrance",
        "payload": {"term": "Fragrance", "definition": "A scent system.",
                    "synonyms": ["perfume", "parfum"]},
        "by": "asha"})
    assert r.status_code == 200 and r.json()["approval_status"] == "Draft"
    assert r.json()["provenance"] == ["HUMAN_CURATED"]
    # edit
    r = client.put(f"{BASE}/domain/cpg.fragrance", json={
        "payload": {"definition": "A fragrance system in a formula."}, "by": "ravi"})
    assert r.json()["version"] == 2 and r.json()["updated_by"] == "ravi"
    # review -> approve
    assert client.post(f"{BASE}/domain/cpg.fragrance/status",
                       json={"status": "In Review", "by": "asha"}).status_code == 200
    r = client.post(f"{BASE}/domain/cpg.fragrance/status",
                    json={"status": "Approved", "by": "lead"})
    assert r.json()["approval_status"] == "Approved"


def test_illegal_status_transition_is_a_400(client):
    client.get(BASE)
    client.post(f"{BASE}/domain", json={"id": "cpg.x", "payload": {"term": "X"}})
    r = client.post(f"{BASE}/domain/cpg.x/status", json={"status": "Published", "by": "a"})
    assert r.status_code == 400


def test_editing_an_approved_concept_reopens_it(client):
    client.get(BASE)
    r = client.put(f"{BASE}/domain/cpg.brand",
                   json={"payload": {"definition": "Our words."}, "by": "asha"})
    assert r.status_code == 200
    assert r.json()["approval_status"] == "In Review"      # not silently replaced


def test_process_create_with_branching_relationship(client):
    client.get(BASE)
    r = client.post(f"{BASE}/process", json={
        "id": "proc.consumer_test",
        "payload": {"name": "Consumer Test", "stage": "Validation"},
        "relationships": [{"predicate": "depends_on", "target": "proc.stability",
                           "confidence": 0.9},
                          {"predicate": "repeats_to", "target": "proc.formulate"}],
        "by": "asha"})
    assert r.status_code == 200
    rels = {x["predicate"] for x in r.json()["relationships"]}
    assert "depends_on" in rels and "repeats_to" in rels


def test_bad_layer_is_404(client):
    client.get(BASE)
    assert client.get(f"{BASE}/nonsense").status_code == 404


def test_delete_and_audit(client):
    client.get(BASE)
    client.post(f"{BASE}/domain", json={"id": "cpg.temp", "payload": {"term": "Temp"}, "by": "a"})
    assert client.delete(f"{BASE}/domain/cpg.temp", params={"by": "a"}).status_code == 200
    assert client.delete(f"{BASE}/domain/cpg.temp").status_code == 404
    r = client.get(f"{BASE}/audit", params={"cid": "cpg.temp"})
    actions = [a["action"] for a in r.json()["audit"]]
    assert "created" in actions and "deleted" in actions


def test_seed_endpoint_is_idempotent(client):
    r = client.post(f"{BASE}/seed")
    assert r.status_code == 200
    assert r.json()["domain"]["added"] == 17 and r.json()["process"]["added"] == 9
    r2 = client.post(f"{BASE}/seed")
    assert r2.json()["domain"]["added"] == 0 and r2.json()["domain"]["skipped"] == 17


def test_foundation_list_reports_repositories(client):
    client.get(BASE)                                   # seed via read
    r = client.get("/api/knowledge/foundation")
    assert r.status_code == 200
    repos = {x["repo"]: x for x in r.json()["repositories"]}
    assert repos[REPO]["layers"]["DOMAIN"]["trusted"] == 17
    assert repos[REPO]["layers"]["PROCESS"]["total"] == 9
    assert any(s["name"] == REPO for s in r.json()["shipped"])
