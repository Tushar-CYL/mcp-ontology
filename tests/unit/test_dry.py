"""DRY / rule of three: similar things suggest an interface."""

from __future__ import annotations

import duckdb
import pytest

from ontology import dry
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


def _thing(key, name, fields, links_to=()):
    return {
        "key": key, "name": name,
        "fields": [{"label": f, "column": f, "role": "attribute"} for f in fields],
        "_neighbors": list(links_to),
    }


def _view(things):
    links = []
    for t in things:
        for n in t.pop("_neighbors", []):
            links.append({"from_thing": t["name"], "to_thing": n,
                          "key": f"{t['key']}->{n}"})
    return {"things": things, "links": links, "interfaces": []}


def test_rule_of_three_suggests_interface():
    view = _view([
        _thing("Restaurant", "Restaurant",
               ["address", "capacity", "name", "phone"], ["City"]),
        _thing("Office", "Office",
               ["address", "capacity", "name", "floor"], ["City"]),
        _thing("Arena", "Arena",
               ["address", "capacity", "name", "seats"], ["City"]),
        _thing("Invoice", "Invoice", ["amount", "due_date"], ["Customer"]),
    ])
    tips = dry.suggest_from_view(view)
    iface = [t for t in tips if t["kind"] == "interface"]
    assert iface, tips
    best = iface[0]
    keys = {t["key"] for t in best["things"]}
    assert keys == {"Restaurant", "Office", "Arena"}
    assert best["score"] >= 0.7
    assert "address" in best["shared_fields"]
    assert best["proposed_interface"]


def test_already_sharing_interface_skipped():
    view = _view([
        _thing("Restaurant", "Restaurant", ["address", "capacity", "name"]),
        _thing("Office", "Office", ["address", "capacity", "name"]),
        _thing("Arena", "Arena", ["address", "capacity", "name"]),
    ])
    view["interfaces"] = [{
        "key": "iface:building", "name": "Building",
        "implements": ["Restaurant", "Office", "Arena"],
    }]
    tips = dry.suggest_from_view(view)
    assert not [t for t in tips if t["kind"] == "interface"]


def test_merge_hint_for_near_twins():
    view = _view([
        _thing("Customer", "Customer",
               ["name", "email", "phone", "address", "segment"]),
        _thing("Cust", "CustomerAccount",
               ["name", "email", "phone", "address", "segment"]),
        _thing("Product", "Product", ["sku", "price"]),
    ])
    tips = dry.suggest_from_view(view)
    merges = [t for t in tips if t["kind"] == "merge"]
    assert merges, tips
    keys = {t["key"] for t in merges[0]["things"]}
    assert keys == {"Customer", "Cust"}
    assert dry._name_overlap("Customer", "CustomerAccount") >= 0.4


def test_apply_creates_interface_and_implements():
    g = _Graph()
    reg.ensure(g)
    reg.create(g, "demo", "Demo", sources=[{"source_id": "s1"}])
    for key in ("Restaurant", "Office", "Arena"):
        reg.put(g, "demo", "concept", key, {"description": key})
    out = dry.apply_interface(
        g, "demo", name="BuildingLike",
        thing_keys=["Restaurant", "Office", "Arena"],
        properties=["address", "capacity"])
    assert out["interface"]["name"] == "BuildingLike"
    assert set(out["implemented"]) == {"Restaurant", "Office", "Arena"}
    assert set(ifaces.things_for(g, "demo", "BuildingLike")) == {
        "Restaurant", "Office", "Arena"}


def test_pair_score_identical():
    s = {"f:address", "f:name", "n:city"}
    assert dry.pair_score(s, s) == 1.0
    assert dry.pair_score(s, set()) == 0.0
