"""Shared contracts: create, lock (closed for edit), multi-implement."""

from __future__ import annotations

import duckdb
import pytest

from ontology import interfaces as ifaces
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
    reg.create(graph, "demo", "Demo", sources=[{"source_id": "s1"}])
    reg.put(graph, "demo", "concept", "Restaurant", {"description": "A place that serves food."})
    reg.put(graph, "demo", "concept", "Office", {"description": "A workplace."})
    reg.put(graph, "demo", "concept", "Arena", {"description": "A venue."})
    return graph


def test_create_list_and_implement(g):
    iface = ifaces.create(g, "demo", "Building",
                          description="Has an address and capacity.",
                          properties=["address", {"name": "capacity", "role": "measure"}])
    assert iface["key"] == "iface:building"
    assert iface["locked"] is False
    assert [p["name"] for p in iface["properties"]] == ["address", "capacity"]

    ifaces.implement(g, "demo", "Restaurant", "Building")
    ifaces.implement(g, "demo", "Office", "iface:building")
    listed = ifaces.list_interfaces(g, "demo")
    assert len(listed) == 1
    assert set(listed[0]["implements"]) == {"Restaurant", "Office"}
    assert ifaces.interfaces_for_thing(g, "demo", "Restaurant") == ["iface:building"]


def test_multi_implement(g):
    ifaces.create(g, "demo", "Building")
    ifaces.create(g, "demo", "Schedulable", properties=["hours"])
    ifaces.implement(g, "demo", "Arena", "Building")
    ifaces.implement(g, "demo", "Arena", "Schedulable")
    keys = ifaces.interfaces_for_thing(g, "demo", "Arena")
    assert set(keys) == {"iface:building", "iface:schedulable"}


def test_locked_blocks_update_allows_implement(g):
    ifaces.create(g, "demo", "Building", description="v1")
    ifaces.set_locked(g, "demo", "Building", True, by="you")
    locked = ifaces.get(g, "demo", "Building")
    assert locked["locked"] is True
    with pytest.raises(ifaces.InterfaceError, match="locked"):
        ifaces.update(g, "demo", "Building", description="v2")
    # Still open for new implementing things
    out = ifaces.implement(g, "demo", "Restaurant", "Building")
    assert out["thing"] == "Restaurant"
    ifaces.set_locked(g, "demo", "Building", False)
    updated = ifaces.update(g, "demo", "Building", description="v2")
    assert updated["description"] == "v2"
    assert updated["locked"] is False


def test_duplicate_name_rejected(g):
    ifaces.create(g, "demo", "Building")
    with pytest.raises(ifaces.InterfaceError, match="already exists"):
        ifaces.create(g, "demo", "Building")


def test_unknown_thing_rejected(g):
    ifaces.create(g, "demo", "Building")
    with pytest.raises(ifaces.InterfaceError, match="no thing"):
        ifaces.implement(g, "demo", "NotAThing", "Building")


def test_remove_implement(g):
    ifaces.create(g, "demo", "Building")
    ifaces.implement(g, "demo", "Office", "Building")
    ifaces.remove_implement(g, "demo", "Office", "Building")
    assert ifaces.things_for(g, "demo", "Building") == []


def test_delete_interface_removes_implements(g):
    ifaces.create(g, "demo", "Building")
    ifaces.implement(g, "demo", "Restaurant", "Building")
    ifaces.implement(g, "demo", "Office", "Building")
    out = ifaces.delete(g, "demo", "Building")
    assert out["deleted"] == "iface:building"
    assert out["implements_removed"] == 2
    assert ifaces.list_interfaces(g, "demo") == []


def test_delete_locked_interface_blocked(g):
    ifaces.create(g, "demo", "Building")
    ifaces.set_locked(g, "demo", "Building", True)
    with pytest.raises(ifaces.InterfaceError, match="locked"):
        ifaces.delete(g, "demo", "Building")


def test_attach_to_view(g):
    ifaces.create(g, "demo", "Building")
    ifaces.implement(g, "demo", "Restaurant", "Building")
    view = {"things": [{"key": "Restaurant", "name": "Restaurant"},
                       {"key": "Office", "name": "Office"}]}
    out = ifaces.attach_to_view(g, "demo", view)
    assert len(out["interfaces"]) == 1
    assert out["things"][0]["implements"] == ["iface:building"]
    assert out["things"][1]["implements"] == []


def test_kept_across_kinds():
    from ontology.simple import KEEP_KINDS
    from ontology.registry import KINDS
    assert "interface" in KEEP_KINDS and "implements" in KEEP_KINDS
    assert "interface" in KINDS and "implements" in KINDS
