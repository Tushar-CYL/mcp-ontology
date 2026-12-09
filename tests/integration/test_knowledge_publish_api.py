"""Validation and publishing over HTTP: validate a repository, publish a
version, list and fetch versions, diff two versions, and refuse to publish
knowledge that fails validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.server import create_app

REPO = "cpg_personal_care"
BASE = f"/api/knowledge/foundation/{REPO}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        c.get(BASE)                 # seed the foundation
        yield c


def test_validate_endpoint_is_clean_for_the_seed(client):
    r = client.get(f"{BASE}/validate")
    assert r.status_code == 200
    assert r.json()["ok"] is True and r.json()["counts"]["error"] == 0


def test_publish_then_list_and_fetch_versions(client):
    r = client.post(f"{BASE}/publish", json={"by": "lead", "notes": "first"})
    assert r.status_code == 200 and r.json()["version"] == 1
    assert len(r.json()["items"]) == 26
    versions = client.get(f"{BASE}/versions").json()["versions"]
    assert len(versions) == 1 and versions[0]["version"] == 1
    snap = client.get(f"{BASE}/versions/1").json()
    assert snap["version"] == 1 and len(snap["items"]) == 26


def test_diff_between_two_published_versions(client):
    client.post(f"{BASE}/publish", json={"by": "lead"})                   # v1
    client.post(f"{BASE}/domain", json={"id": "cpg.fragrance",
                "payload": {"term": "Fragrance", "definition": "A scent system."},
                "status": "Approved", "by": "asha"})
    client.post(f"{BASE}/publish", json={"by": "lead"})                   # v2
    d = client.get(f"{BASE}/diff", params={"a": 1, "b": 2}).json()
    assert {"layer": "DOMAIN", "id": "cpg.fragrance"} in d["added"]


def test_publish_refuses_invalid_knowledge_with_400(client):
    client.post(f"{BASE}/domain", json={"id": "cpg.bad",
                "payload": {"term": "Bad", "definition": "x"},
                "relationships": [{"predicate": "belongs_to", "target": "cpg.ghost"}],
                "status": "Approved", "by": "asha"})
    r = client.post(f"{BASE}/publish", json={"by": "lead"})
    assert r.status_code == 400 and "validation" in r.json()["error"]["message"]


def test_validate_flags_the_injected_problem(client):
    client.post(f"{BASE}/domain", json={"id": "cpg.bad",
                "payload": {"term": "Bad", "definition": "x"},
                "relationships": [{"predicate": "belongs_to", "target": "cpg.ghost"}],
                "status": "Approved", "by": "asha"})
    r = client.get(f"{BASE}/validate").json()
    assert r["ok"] is False
    assert any(i["code"] == "dangling_reference" for i in r["issues"])
