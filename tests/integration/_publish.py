"""Test helper: take an ontology built through the app from draft to live, the
way a person does (certify, then publish), so a test can read it as an agent."""

from __future__ import annotations


def publish_via_api(client, oid: str, headers: dict | None = None) -> dict:
    """Certify (acknowledging any open conflicts) and publish through HTTP."""
    h = headers or {}
    r = client.post(f"/api/onto/{oid}/lifecycle/certify", headers=h,
                    json={"note": "test", "acknowledge_conflicts": True})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/onto/{oid}/lifecycle/publish", headers=h, json={"notes": "test"})
    assert r.status_code == 200, r.text
    return r.json()
