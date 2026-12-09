"""Scheduled refresh over HTTP, and the background scheduler that drives it."""

from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from tests.integration.test_lifecycle import CREATOR, REVIEWER, STRANGER, _shop
from tests.integration.test_lifecycle_api import _as, _build_via_the_app


def _make_app(tmp_path, monkeypatch, scheduler=False):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    if scheduler:
        monkeypatch.setenv("STRATA_SCHEDULER", "1")
        monkeypatch.setenv("STRATA_SCHEDULER_TICK", "0.2")
    else:
        monkeypatch.delenv("STRATA_SCHEDULER", raising=False)
    shop = str(_shop(tmp_path / "shop.db"))
    return create_app(tmp_path / "g.duckdb", warm=False), shop


def _live(client, shop, who=CREATOR):
    oid = _build_via_the_app(client, shop)
    base = f"/api/onto/{oid}/lifecycle"
    client.post(f"{base}/certify", headers=_as(who), json={})
    assert client.post(f"{base}/publish", headers=_as(who), json={}).status_code == 200
    return oid


def _add_rows(shop, n=30):
    db = sqlite3.connect(shop)
    db.executemany("insert into sale values(?,?,?,?)", [(20_000 + i, 9.0, "open", 1) for i in range(n)])
    db.commit()
    db.close()


def test_the_schedule_over_http(tmp_path, monkeypatch):
    app, shop = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        oid = _live(client, shop)
        url = f"/api/onto/{oid}/refresh"
        first = client.get(url, headers=_as(CREATOR)).json()
        assert first["every_hours"] is None and first["policy"] == "off"
        put = client.put(url, headers=_as(CREATOR), json={"every_hours": 12, "policy": "notify"})
        assert put.status_code == 200 and put.json()["every_hours"] == 12
        assert client.get(url, headers=_as(CREATOR)).json()["policy"] == "notify"
        bad = client.put(url, headers=_as(CREATOR), json={"every_hours": 12, "policy": "yolo"})
        assert bad.status_code in (400, 422)
        assert client.put(url, headers=_as(CREATOR), json={"every_hours": 0, "policy": "notify"}).status_code in (400, 422)
        # a stranger cannot even see it
        assert client.get(url, headers=_as(STRANGER)).status_code in (403, 404)
        assert client.put(url, headers=_as(STRANGER), json={"every_hours": 1, "policy": "auto"}).status_code in (403, 404)


def test_check_now_runs_as_a_job_and_reports(tmp_path, monkeypatch):
    app, shop = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        oid = _live(client, shop)
        _add_rows(shop)
        r = client.post(f"/api/onto/{oid}/refresh/run", headers=_as(CREATOR))
        assert r.status_code == 202
        job = r.json()["job_id"]
        for _ in range(300):
            j = client.get(f"/api/jobs/{job}", headers=_as(CREATOR)).json()
            if j["status"] != "running":
                break
            time.sleep(0.2)
        assert j["status"] == "done", j.get("error")
        assert j["result"]["changed"] is True
        got = client.get(f"/api/onto/{oid}/refresh", headers=_as(CREATOR)).json()
        assert got["last_check_at"] and got["last_result"]["changed"] is True
        # the live version is untouched: agents still read v1
        assert client.get("/api/repository", headers=_as(CREATOR)).json()["ontologies"][0]["version"] == 1


def test_the_background_scheduler_checks_what_is_due(tmp_path, monkeypatch):
    app, shop = _make_app(tmp_path, monkeypatch, scheduler=True)
    with TestClient(app) as client:
        oid = _live(client, shop)
        client.put(f"/api/onto/{oid}/refresh", headers=_as(CREATOR),
                   json={"every_hours": 1, "policy": "notify"})
        for _ in range(60):
            got = client.get(f"/api/onto/{oid}/refresh", headers=_as(CREATOR)).json()
            if got["last_check_at"]:
                break
            time.sleep(0.2)
        assert got["last_check_at"], "the scheduler never ran"
        assert got["last_result"]["action"] == "none"          # nothing had changed


def test_the_scheduler_is_off_unless_asked(tmp_path, monkeypatch):
    app, shop = _make_app(tmp_path, monkeypatch, scheduler=False)
    with TestClient(app) as client:
        assert getattr(client.app.state, "scheduler", None) is None
