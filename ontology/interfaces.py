"""Shared contracts (interfaces) over ontology things.

Inspired by domain-driven design: Restaurant, Office, Arena can all implement
``Building`` so one workflow / agent prompt works across them.

* Interfaces are deliberate — people create them; rebuilds keep them.
* A locked (certified) interface is closed for modification; still open for
  new implementing things (open/closed).
* Multi-implement is allowed (Arena implements Building + Schedulable).
"""

from __future__ import annotations

import re

from ontology import registry as reg

KIND = "interface"
IMPL_KIND = "implements"


class InterfaceError(ValueError):
    """A request the interface layer refuses, in plain words."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "interface"


def _now() -> str:
    return reg._now()


def _iface_key(name: str) -> str:
    return f"iface:{_slug(name)}"


def _impl_key(thing_key: str, iface_key: str) -> str:
    return f"{thing_key}::{iface_key}"


def _gate(graph, ontology_id: str, by: str | None, capability: str) -> None:
    """RBAC when ``by`` is an email; library/demo calls with ``you`` skip here
    (HTTP routes always pass the signed-in email)."""
    if by and "@" in str(by):
        from ontology import rbac
        rbac.require(graph, ontology_id, by, capability)


def list_interfaces(graph, ontology_id: str) -> list[dict]:
    reg.get(graph, ontology_id)
    out = []
    impls = list_implements(graph, ontology_id)
    by_iface: dict[str, list[str]] = {}
    for row in impls:
        by_iface.setdefault(row["interface"], []).append(row["thing"])
    for item in reg.items(graph, ontology_id, kind=KIND):
        if item["status"] == "rejected":
            continue
        p = item["payload"]
        key = item["key"]
        out.append({
            "key": key,
            "name": p.get("name") or key.replace("iface:", ""),
            "description": p.get("description") or "",
            "properties": list(p.get("properties") or []),
            "required_links": list(p.get("required_links") or []),
            "locked": bool(p.get("locked")),
            "locked_at": p.get("locked_at"),
            "locked_by": p.get("locked_by"),
            "implements": sorted(by_iface.get(key, [])),
            "by": p.get("by") or "you",
            "updated_at": item.get("updated_at"),
        })
    return sorted(out, key=lambda x: x["name"].lower())


def list_implements(graph, ontology_id: str) -> list[dict]:
    rows = []
    for item in reg.items(graph, ontology_id, kind=IMPL_KIND):
        if item["status"] == "rejected":
            continue
        p = item["payload"]
        rows.append({
            "key": item["key"],
            "thing": p.get("thing") or "",
            "interface": p.get("interface") or "",
            "by": p.get("by") or "you",
        })
    return rows


def get(graph, ontology_id: str, key: str) -> dict:
    for iface in list_interfaces(graph, ontology_id):
        if iface["key"] == key or iface["name"].lower() == str(key).lower():
            return iface
    raise KeyError(f"no interface {key!r}")


def create(graph, ontology_id: str, name: str, *, description: str = "",
           properties: list | None = None, required_links: list | None = None,
           by: str = "you") -> dict:
    _gate(graph, ontology_id, by, "edit")
    name = str(name or "").strip()
    if not name:
        raise InterfaceError("an interface needs a name")
    key = _iface_key(name)
    existing = {i["key"] for i in reg.items(graph, ontology_id, kind=KIND)}
    if key in existing:
        raise InterfaceError(f"interface {name!r} already exists")
    props = _clean_props(properties or [])
    payload = {
        "name": name,
        "description": str(description or "").strip(),
        "properties": props,
        "required_links": [str(x).strip() for x in (required_links or []) if str(x).strip()],
        "locked": False,
        "by": by or "you",
    }
    reg.put(graph, ontology_id, KIND, key, payload, fact=True,
            owner=by or "you",
            evidence=[f"Interface {name} created"])
    return get(graph, ontology_id, key)


def update(graph, ontology_id: str, key: str, *, description: str | None = None,
           properties: list | None = None, required_links: list | None = None,
           by: str = "you") -> dict:
    _gate(graph, ontology_id, by, "edit")
    iface = get(graph, ontology_id, key)
    if iface["locked"]:
        raise InterfaceError(
            f"{iface['name']} is locked (closed for modification). Unlock it first, "
            "or extend it by implementing new things.")
    payload = {
        "name": iface["name"],
        "description": iface["description"] if description is None else str(description).strip(),
        "properties": iface["properties"] if properties is None else _clean_props(properties),
        "required_links": (iface["required_links"] if required_links is None
                           else [str(x).strip() for x in required_links if str(x).strip()]),
        "locked": False,
        "by": by or iface.get("by") or "you",
    }
    reg.put(graph, ontology_id, KIND, iface["key"], payload, fact=True,
            owner=by or "you",
            evidence=[f"Interface {iface['name']} updated"])
    return get(graph, ontology_id, iface["key"])


def set_locked(graph, ontology_id: str, key: str, locked: bool, *, by: str = "you") -> dict:
    """Lock = closed for modification; still open for new implementing things."""
    _gate(graph, ontology_id, by, "certify")
    iface = get(graph, ontology_id, key)
    # Re-read raw payload
    items = {i["key"]: i for i in reg.items(graph, ontology_id, kind=KIND)}
    item = items.get(iface["key"])
    if not item:
        raise KeyError(f"no interface {key!r}")
    payload = dict(item["payload"])
    payload["locked"] = bool(locked)
    if locked:
        payload["locked_at"] = _now()
        payload["locked_by"] = by or "you"
    else:
        payload["locked_at"] = None
        payload["locked_by"] = None
    reg.put(graph, ontology_id, KIND, iface["key"], payload, fact=True,
            owner=by or "you",
            evidence=[f"Interface {iface['name']} {'locked' if locked else 'unlocked'}"])
    return get(graph, ontology_id, iface["key"])


def implement(graph, ontology_id: str, thing_key: str, interface_key: str,
              *, by: str = "you") -> dict:
    _gate(graph, ontology_id, by, "edit")
    iface = get(graph, ontology_id, interface_key)
    thing_key = str(thing_key).strip()
    if not thing_key:
        raise InterfaceError("name the thing that implements this interface")
    # Thing must exist as a concept (match key or display name in payload).
    concept_items = [i for i in reg.items(graph, ontology_id, kind="concept")
                     if i["status"] != "rejected"]
    by_key = {i["key"]: i for i in concept_items}
    if thing_key not in by_key:
        needle = thing_key.lower()
        match = next((i for i in concept_items
                      if str(i["payload"].get("name") or i["key"]).lower() == needle), None)
        if not match:
            raise InterfaceError(f"no thing {thing_key!r} in this ontology")
        thing_key = match["key"]
    key = _impl_key(thing_key, iface["key"])
    payload = {"thing": thing_key, "interface": iface["key"], "by": by or "you"}
    reg.put(graph, ontology_id, IMPL_KIND, key, payload, fact=True,
            owner=by or "you",
            evidence=[f"{thing_key} implements {iface['name']}"])
    return {"thing": thing_key, "interface": iface["key"], "interface_name": iface["name"]}


def remove_implement(graph, ontology_id: str, thing_key: str, interface_key: str,
                     *, by: str = "you") -> dict:
    _gate(graph, ontology_id, by, "edit")
    iface = get(graph, ontology_id, interface_key)
    key = _impl_key(thing_key, iface["key"])
    with graph.lock:
        graph.con.execute(
            "DELETE FROM eo_items WHERE ontology_id = ? AND kind = ? AND key = ?",
            [ontology_id, IMPL_KIND, key])
    return {"removed": key}


def delete(graph, ontology_id: str, key: str, *, by: str = "you") -> dict:
    """Remove an interface and every implements link to it."""
    _gate(graph, ontology_id, by, "edit")
    iface = get(graph, ontology_id, key)
    if iface["locked"]:
        raise InterfaceError(
            f"{iface['name']} is locked. Unlock it before deleting.")
    impl_keys = [
        r["key"] for r in list_implements(graph, ontology_id)
        if r["interface"] == iface["key"]
    ]
    with graph.lock:
        for ik in impl_keys:
            graph.con.execute(
                "DELETE FROM eo_items WHERE ontology_id = ? AND kind = ? AND key = ?",
                [ontology_id, IMPL_KIND, ik])
        graph.con.execute(
            "DELETE FROM eo_items WHERE ontology_id = ? AND kind = ? AND key = ?",
            [ontology_id, KIND, iface["key"]])
    return {"deleted": iface["key"], "name": iface["name"],
            "implements_removed": len(impl_keys)}


def things_for(graph, ontology_id: str, interface_key: str) -> list[str]:
    iface = get(graph, ontology_id, interface_key)
    return list(iface["implements"])


def interfaces_for_thing(graph, ontology_id: str, thing_key: str) -> list[str]:
    return [r["interface"] for r in list_implements(graph, ontology_id)
            if r["thing"] == thing_key]


def _clean_props(properties: list) -> list[dict]:
    out = []
    seen = set()
    for p in properties:
        if isinstance(p, str):
            name = p.strip()
            role = ""
        else:
            name = str((p or {}).get("name") or "").strip()
            role = str((p or {}).get("role") or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "role": role})
    return out


def attach_to_view(graph, ontology_id: str, view: dict) -> dict:
    """Add interfaces + per-thing implements onto an ontology view (additive)."""
    try:
        ifaces = list_interfaces(graph, ontology_id)
    except Exception:  # noqa: BLE001
        view["interfaces"] = []
        return view
    by_thing: dict[str, list[str]] = {}
    for iface in ifaces:
        for t in iface["implements"]:
            by_thing.setdefault(t, []).append(iface["key"])
    for thing in view.get("things") or []:
        thing["implements"] = by_thing.get(thing["key"], [])
    view["interfaces"] = ifaces
    return view
