"""The lifecycle and repository over HTTP, with different signed-in people."""

from __future__ import annotations

import io
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from tests.integration.test_lifecycle import CREATOR, REVIEWER, STRANGER, _shop


def _as(email: str) -> dict:
    return {"x-strata-user": email}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    shop = str(_shop(tmp_path / "shop.db"))
    with TestClient(create_app(tmp_path / "g.duckdb", warm=False)) as client:
        yield client, shop


def _build_via_the_app(client, shop, name="Shop", who=CREATOR) -> str:
    """Build an ontology the way the screen does: a job, started by an HTTP call."""
    r = client.post("/api/onto/build", headers=_as(who),
                    json={"name": name, "paths": [{"path": shop, "name": "shop"}]})
    assert r.status_code == 202, r.text
    job = r.json()["job_id"]
    for _ in range(300):
        j = client.get(f"/api/jobs/{job}", headers=_as(who)).json()
        if j["status"] != "running":
            break
        time.sleep(0.2)
    assert j["status"] == "done", j.get("error")
    return j["result"]["ontology"]


def test_a_build_started_from_the_app_ends_as_a_draft(api):
    client, shop = api
    oid = _build_via_the_app(client, shop)
    life = client.get(f"/api/onto/{oid}/lifecycle", headers=_as(CREATOR)).json()
    assert life["status"] == "draft" and life["live_version"] is None
    assert life["versions"] == []
    assert "submit" in life["allowed"]
    # not live: the repository is empty and agents have nothing
    assert client.get("/api/repository", headers=_as(CREATOR)).json()["count"] == 0
    assert client.get(f"/api/repository/{oid}", headers=_as(CREATOR)).status_code == 404


def test_review_certify_publish_over_http(api):
    client, shop = api
    oid = _build_via_the_app(client, shop)
    base = f"/api/onto/{oid}/lifecycle"

    # the creator hands it to a domain expert
    r = client.post(f"{base}/submit", headers=_as(CREATOR),
                    json={"reviewer": REVIEWER, "note": "please review"})
    assert r.status_code == 200 and r.json()["status"] == "in_review"

    # the reviewer can open it, sees it in their inbox; a stranger cannot
    assert client.get(base, headers=_as(REVIEWER)).status_code == 200
    assert client.get(base, headers=_as(STRANGER)).status_code == 404
    inbox = client.get("/api/repository/inbox", headers=_as(REVIEWER)).json()
    assert [i["id"] for i in inbox["to_review"]] == [oid]
    assert inbox["to_review"][0]["note"] == "please review"

    # refusals are 403 / 400, with a reason
    assert client.post(f"{base}/certify", headers=_as(CREATOR), json={}).status_code == 403
    assert client.post(f"{base}/publish", headers=_as(CREATOR), json={}).status_code == 400
    assert client.post(f"{base}/request-changes", headers=_as(REVIEWER),
                       json={"note": ""}).status_code == 400

    r = client.post(f"{base}/certify", headers=_as(REVIEWER), json={"note": "good"})
    assert r.status_code == 200 and r.json()["status"] == "certified"
    assert client.get("/api/repository/inbox", headers=_as(REVIEWER)).json()["to_review"] == []

    r = client.post(f"{base}/publish", headers=_as(CREATOR), json={"notes": "first"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "published" and body["published"] == f"{oid}@v1"

    # it is on the shelf, and everyone signed in can see it
    for who in (CREATOR, REVIEWER, STRANGER):
        shelf = client.get("/api/repository", headers=_as(who)).json()
        assert shelf["count"] == 1
        item = shelf["ontologies"][0]
        assert item["ref"] == f"{oid}@v1" and item["certified_by"] == REVIEWER
        assert item["health"]["state"] == "current" and item["counts"]["things"] >= 2
    assert client.get("/api/repository", headers=_as(CREATOR)).json()["ontologies"][0]["mine"]
    assert not client.get("/api/repository", headers=_as(STRANGER)).json()["ontologies"][0]["mine"]


def test_the_sent_back_loop_over_http(api):
    client, shop = api
    oid = _build_via_the_app(client, shop)
    base = f"/api/onto/{oid}/lifecycle"
    client.post(f"{base}/submit", headers=_as(CREATOR), json={"reviewer": REVIEWER})
    r = client.post(f"{base}/request-changes", headers=_as(REVIEWER),
                    json={"note": "Define what a segment is"})
    assert r.json()["status"] == "changes_requested"
    back = client.get("/api/repository/inbox", headers=_as(CREATOR)).json()["returned"]
    assert back and back[0]["id"] == oid and back[0]["note"] == "Define what a segment is"


def test_the_repository_detail_and_the_bundle(api):
    client, shop = api
    oid = _build_via_the_app(client, shop)
    base = f"/api/onto/{oid}/lifecycle"
    client.post(f"{base}/certify", headers=_as(CREATOR), json={"note": "solo"})
    client.post(f"{base}/publish", headers=_as(CREATOR), json={})

    detail = client.get(f"/api/repository/{oid}", headers=_as(STRANGER)).json()
    assert detail["ref"] == f"{oid}@v1" and detail["history"][0]["cert_mode"] == "self"

    z = client.get(f"/api/repository/{oid}/bundle", headers=_as(STRANGER))
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert "manifest.json" in names and "definitions.json" in names
    assert any(n.startswith("ontology/") for n in names)
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(z.content)).read("manifest.json"))
    assert manifest["ref"] == f"{oid}@v1" and manifest["certification"] == "self"
    assert manifest["sources_at_publish"][0]["source_id"] == "shop"

    graph = client.get(f"/api/repository/{oid}/bundle?graph_files=true", headers=_as(CREATOR))
    gnames = zipfile.ZipFile(io.BytesIO(graph.content)).namelist()
    assert any(n.startswith("graph/") for n in gnames)

    # an unpublished ontology has no bundle
    other = _build_via_the_app(client, shop, name="Draft only")
    assert client.get(f"/api/repository/{other}/bundle", headers=_as(CREATOR)).status_code == 404


def test_data_that_moved_on_is_flagged_on_the_shelf(api, tmp_path):
    client, shop = api
    oid = _build_via_the_app(client, shop)
    base = f"/api/onto/{oid}/lifecycle"
    client.post(f"{base}/certify", headers=_as(CREATOR), json={})
    client.post(f"{base}/publish", headers=_as(CREATOR), json={})
    item = client.get("/api/repository", headers=_as(CREATOR)).json()["ontologies"][0]
    assert item["health"]["state"] == "current"
    # new rows arrive and the source is rebuilt
    import sqlite3
    db = sqlite3.connect(shop)
    db.executemany("insert into sale values(?,?,?,?)",
                   [(1000 + i, 9.0, "open", 1) for i in range(30)])
    db.commit()
    db.close()
    plat = client.app.state.platform
    plat.layer.add_source(shop, source="shop", rebuild=True)
    item = client.get("/api/repository", headers=_as(CREATOR)).json()["ontologies"][0]
    assert item["health"]["state"] == "stale" and item["health"]["data_changed"] is True
    src = item["health"]["sources"][0]
    assert src["rows_delta"] > 0
    assert item["version"] == 1                    # still the live v1: agents unaffected


def test_the_older_publish_route_cannot_skip_certification(api):
    """POST /api/eo/{id}/publish used to freeze any draft. Inside the app it
    must obey the same gate: no certification, no live version."""
    client, shop = api
    oid = _build_via_the_app(client, shop, name="Gate")
    r = client.post(f"/api/eo/{oid}/publish", headers=_as(CREATOR), json={"by": CREATOR, "notes": "x"})
    assert r.status_code == 400 and "certif" in r.text.lower()
    assert client.get("/api/repository", headers=_as(CREATOR)).json()["count"] == 0
    # once certified it works, and lands as the first live version
    client.post(f"/api/onto/{oid}/lifecycle/certify", headers=_as(CREATOR),
                json={"note": "ok", "acknowledge_conflicts": True})
    r = client.post(f"/api/eo/{oid}/publish", headers=_as(CREATOR), json={"by": CREATOR, "notes": "x"})
    assert r.status_code == 200 and r.json()["version"] == 1
