"""RBAC: viewer cannot certify/publish; editor can edit; approver/owner can approve."""

from __future__ import annotations

import duckdb
import pytest

from ontology import rbac
from ontology import registry as reg


class _Graph:
    def __init__(self):
        self.con = duckdb.connect(":memory:")
        self.lock = __import__("threading").RLock()

    def sql(self, q, args=None):
        with self.lock:
            if args:
                return self.con.execute(q, args).fetchall()
            return self.con.execute(q).fetchall()

    def one(self, q, args=None):
        rows = self.sql(q, args)
        return rows[0][0] if rows else None


@pytest.fixture
def g():
    graph = _Graph()
    reg.ensure(graph)
    reg.create(graph, "demo", "Demo", sources=[{"source_id": "s1"}],
               owner_email="owner@ex.com")
    return graph


def test_owner_is_approver(g):
    assert rbac.role_of(g, "demo", "owner@ex.com") == "approver"
    assert rbac.can(g, "demo", "owner@ex.com", "publish")
    assert rbac.can(g, "demo", "owner@ex.com", "approve_same_as")


def test_viewer_cannot_certify_or_publish(g):
    reg.grant(g, "demo", "view@ex.com", "viewer")
    assert rbac.role_of(g, "demo", "view@ex.com") == "viewer"
    assert rbac.can(g, "demo", "view@ex.com", "read")
    assert not rbac.can(g, "demo", "view@ex.com", "edit")
    assert not rbac.can(g, "demo", "view@ex.com", "certify")
    assert not rbac.can(g, "demo", "view@ex.com", "publish")
    with pytest.raises(rbac.Forbidden):
        rbac.require(g, "demo", "view@ex.com", "certify_term")


def test_editor_can_certify_term_not_publish(g):
    reg.grant(g, "demo", "ed@ex.com", "editor")
    assert rbac.can(g, "demo", "ed@ex.com", "edit")
    assert rbac.can(g, "demo", "ed@ex.com", "certify_term")
    assert rbac.can(g, "demo", "ed@ex.com", "certify_metric")
    assert not rbac.can(g, "demo", "ed@ex.com", "publish")
    assert not rbac.can(g, "demo", "ed@ex.com", "approve_same_as")


def test_approver_can_publish_and_same_as(g):
    reg.grant(g, "demo", "ap@ex.com", "approver")
    assert rbac.can(g, "demo", "ap@ex.com", "publish")
    assert rbac.can(g, "demo", "ap@ex.com", "approve_same_as")
    assert rbac.can(g, "demo", "ap@ex.com", "resolve_graph")
    caps = rbac.capabilities(g, "demo", "ap@ex.com")
    assert caps["can_publish"] and caps["can_approve"]
    assert caps["role"] == "approver"


def test_unsigned_open_ontology_allows_bootstrap():
    graph = _Graph()
    reg.ensure(graph)
    reg.create(graph, "open", "Open", sources=[{"source_id": "s1"}])
    assert rbac.can(graph, "open", None, "edit")
    assert rbac.capabilities(graph, "open", None)["open_access"] is True
