"""Document ingestion over HTTP: upload a customer document by path, stage its
terms as Draft proposals, list them for review, and approve through the normal
lifecycle."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.server import create_app

REPO = "acme_personal_care"
BASE = f"/api/knowledge/foundation/{REPO}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("STRATA_API_TOKENS", raising=False)
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")        # no path restriction in the test
    app = create_app(tmp_path / "g.duckdb", warm=False)
    with TestClient(app) as c:
        c.tmp = tmp_path
        yield c


def _glossary(client, text="Formula (recipe): Our locked master recipe.\nSupplier: An approved vendor.\n"):
    f = client.tmp / "glossary.txt"
    f.write_text(text, encoding="utf-8")
    return str(f)


def test_ingest_stages_drafts_and_lists_them(client):
    r = client.post(f"{BASE}/ingest", json={"path": _glossary(client), "by": "asha"})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 2 and r.json()["document"] == "glossary.txt"
    props = client.get(f"{BASE}/proposals").json()["proposals"]
    assert {p["id"] for p in props} == {"doc.formula", "doc.supplier"}
    assert all(p["provenance"] == ["CUSTOMER_PROVIDED"] for p in props)
    assert all(p["approval_status"] == "Draft" for p in props)


def test_ingested_draft_can_be_reviewed_and_approved(client):
    client.post(f"{BASE}/ingest", json={"path": _glossary(client)})
    assert client.post(f"{BASE}/domain/doc.formula/status",
                       json={"status": "In Review", "by": "asha"}).status_code == 200
    r = client.post(f"{BASE}/domain/doc.formula/status", json={"status": "Approved", "by": "lead"})
    assert r.status_code == 200 and r.json()["approval_status"] == "Approved"
    # now it is trusted knowledge
    approved = client.get(f"{BASE}/domain", params={"status": "Approved"}).json()["items"]
    assert any(i["id"] == "doc.formula" for i in approved)


def test_ingest_a_pdf_path_is_a_clear_400(client):
    f = client.tmp / "doc.pdf"
    f.write_bytes(b"%PDF-1.4")
    r = client.post(f"{BASE}/ingest", json={"path": str(f)})
    assert r.status_code == 400 and "pypdf" in r.json()["error"]["message"]


def test_ingest_does_not_overwrite_an_approved_concept(client):
    # seed a real foundation and approve a concept, then try to ingest over it
    client.post(f"{BASE}/domain", json={"id": "doc.formula",
                "payload": {"term": "Formula", "definition": "the approved one"},
                "status": "Approved", "by": "lead"})
    r = client.post(f"{BASE}/ingest", json={"path": _glossary(client)})
    assert r.json()["added"] == 1 and r.json()["existing"] == 1     # supplier added, formula kept
