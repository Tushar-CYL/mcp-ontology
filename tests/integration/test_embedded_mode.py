"""The whole product on embedded DuckDB, with Postgres unreachable.

This is the office-laptop setup (`run_server.py --embedded`): the graph, the
ontology registry, the lifecycle and the reporting app (chat, reports, metrics,
memory) all live in DuckDB files. The Postgres address below points nowhere, so
any code that still reaches for Postgres fails this test.
"""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from tests.integration.test_lifecycle import CREATOR, _shop

H = {"x-strata-user": CREATOR}


@pytest.fixture
def embedded(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    monkeypatch.setenv("STRATA_GRAPH_BACKEND", "duckdb")
    monkeypatch.setenv("STRATA_APP_DB", "duckdb")
    monkeypatch.setenv("STRATA_GRAPH_PG", "postgresql://nobody:none@127.0.0.1:1/none")
    monkeypatch.setenv("STRATA_DB_PATH", str(tmp_path / "app.duckdb"))      # a schema's name on purpose
    from backend.app.db import duck
    duck.reset()
    shop = str(_shop(tmp_path / "shop.db"))
    with TestClient(create_app(tmp_path / "graphs" / "platform.duckdb", warm=False)) as client:
        yield client, shop
    duck.reset()


def _build(client, shop) -> str:
    r = client.post("/api/onto/build", headers=H,
                    json={"name": "Shop", "mode": "keys", "paths": [{"path": shop, "name": "shop"}]})
    assert r.status_code == 202, r.text
    job = r.json()["job_id"]
    for _ in range(300):
        j = client.get(f"/api/jobs/{job}", headers=H).json()
        if j["status"] != "running":
            break
        time.sleep(0.2)
    assert j["status"] == "done", j.get("error")
    return j["result"]["ontology"]


def _answer(stream: str) -> str:
    out = []
    for line in stream.splitlines():
        if line.startswith("data: "):
            event = json.loads(line[6:])
            if event.get("type") == "text.delta":
                out.append(event["text"])
    return "".join(out)


def test_build_certify_publish_and_ask_without_postgres(embedded):
    client, shop = embedded
    oid = _build(client, shop)
    assert client.post(f"/api/onto/{oid}/lifecycle/certify", headers=H,
                       json={"note": "ok", "acknowledge_conflicts": True}).status_code == 200
    pub = client.post(f"/api/onto/{oid}/lifecycle/publish", headers=H, json={"notes": "v1"})
    assert pub.status_code == 200, pub.text
    shelf = client.get("/api/repository", headers=H).json()
    assert [o["ref"] for o in shelf["ontologies"]] == [f"{oid}@v1"]

    # chat reads the data through the embedded reporting database
    r = client.post(f"/api/chat/{oid}/v2", headers=H, json={"question": "how many customers are there?"})
    assert r.status_code == 200
    assert "customer" in _answer(r.text).lower()


def test_reports_and_memory_work_on_the_embedded_database(embedded):
    client, shop = embedded
    oid = _build(client, shop)
    req = client.get("/api/reports/requirements", params={"ontology": oid}, headers=H)
    assert req.status_code == 200, req.text            # was a 500 when the file was called app.duckdb
    assert req.json()["metrics"], "the dataset's metrics should have been built from its graph"
    # the conversation is remembered across questions
    client.post(f"/api/chat/{oid}/v2", headers=H, json={"question": "how many customers are there?"})
    from backend.app.db import duck
    with duck.connect() as con:
        turns = con.execute("SELECT t.role, t.content FROM app.conversation_turn t "
                            "JOIN app.conversation c ON c.id = t.conversation_id "
                            "WHERE c.ontology_id = %s ORDER BY t.id", [oid]).fetchall()
    assert [t["role"] for t in turns][:2] == ["user", "assistant"]
    assert "customers" in turns[0]["content"]
