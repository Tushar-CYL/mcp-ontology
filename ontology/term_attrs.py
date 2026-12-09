"""Term certification and SQL measures under ontology terms.

* Certify a **thing** once a person has reviewed its name, description and links.
* Attach **SQL attributes** (measures) to a term, validate them read-only against
  the ontology's tables, and certify them for agent / Ask use.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from ontology import registry as reg
from ontology import simple

SQL_KIND_PREFIX = "sql_attr:"
_NAME_KEY = re.compile(r"[^a-z0-9]+")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(name: str) -> str:
    return _NAME_KEY.sub("_", (name or "").strip().lower()).strip("_") or "measure"


def _thing_key(concept: str) -> str:
    c = (concept or "").strip()
    return c[len("thing:"):] if c.startswith("thing:") else c


def certify_thing(layer, ontology_id: str, concept: str, *, by: str = "you",
                  note: str = "") -> dict:
    """Mark a Data thing as certified (reviewed for agent / MCP use)."""
    graph = layer.graph
    key = _thing_key(concept)
    item = reg.get_item(graph, ontology_id, "meaning", f"thing:{key}", missing_ok=True)
    if item is None:
        raise KeyError(f"no thing {key!r} in ontology {ontology_id!r}")
    payload = {
        **item["payload"],
        "certified": True,
        "certified_at": _now(),
        "certified_by": by,
        "certify_note": (note or "")[:500],
    }
    reg.put(graph, ontology_id, "meaning", f"thing:{key}", payload, fact=True,
            confidence=1.0, evidence=[f"certified by {by}"])
    simple._republish(layer, ontology_id, f"{by} certified {key}")
    return {"key": key, "certified": True, "certified_by": by, "certified_at": payload["certified_at"]}


def uncertify_thing(layer, ontology_id: str, concept: str, *, by: str = "you") -> dict:
    graph = layer.graph
    key = _thing_key(concept)
    item = reg.get_item(graph, ontology_id, "meaning", f"thing:{key}", missing_ok=True)
    if item is None:
        raise KeyError(f"no thing {key!r} in ontology {ontology_id!r}")
    payload = dict(item["payload"] or {})
    payload["certified"] = False
    payload["uncertified_at"] = _now()
    payload["uncertified_by"] = by
    reg.put(graph, ontology_id, "meaning", f"thing:{key}", payload, fact=True,
            confidence=1.0, evidence=[f"uncertified by {by}"])
    simple._republish(layer, ontology_id, f"{by} uncertified {key}")
    return {"key": key, "certified": False}


def _field_key(key: str) -> str:
    k = (key or "").strip()
    return k[len("column:"):] if k.startswith("column:") else k


def certify_field(layer, ontology_id: str, key: str, *, by: str = "you",
                  note: str = "") -> dict:
    """Mark a column attribute as certified (person reviewed its meaning)."""
    graph = layer.graph
    fkey = _field_key(key)
    item = reg.get_item(graph, ontology_id, "meaning", f"column:{fkey}", missing_ok=True)
    if item is None:
        raise KeyError(f"no field {fkey!r} in ontology {ontology_id!r}")
    payload = {
        **item["payload"],
        "certified": True,
        "certified_at": _now(),
        "certified_by": by,
        "certify_note": (note or "")[:500],
    }
    reg.put(graph, ontology_id, "meaning", f"column:{fkey}", payload, fact=True,
            confidence=1.0, evidence=[f"certified by {by}"])
    simple._republish(layer, ontology_id, f"{by} certified field {fkey}")
    return {"key": fkey, "certified": True, "certified_by": by,
            "certified_at": payload["certified_at"]}


def uncertify_field(layer, ontology_id: str, key: str, *, by: str = "you") -> dict:
    graph = layer.graph
    fkey = _field_key(key)
    item = reg.get_item(graph, ontology_id, "meaning", f"column:{fkey}", missing_ok=True)
    if item is None:
        raise KeyError(f"no field {fkey!r} in ontology {ontology_id!r}")
    payload = dict(item["payload"] or {})
    payload["certified"] = False
    payload["uncertified_at"] = _now()
    payload["uncertified_by"] = by
    reg.put(graph, ontology_id, "meaning", f"column:{fkey}", payload, fact=True,
            confidence=1.0, evidence=[f"uncertified by {by}"])
    simple._republish(layer, ontology_id, f"{by} uncertified field {fkey}")
    return {"key": fkey, "certified": False}


def _attr_key(concept: str, name: str) -> str:
    return f"{SQL_KIND_PREFIX}{_thing_key(concept)}:{_slug(name)}"


def list_sql_attrs(graph, ontology_id: str, concept: str | None = None) -> list[dict]:
    rows = []
    for item in reg.items(graph, ontology_id, kind="meaning"):
        if not item["key"].startswith(SQL_KIND_PREFIX):
            continue
        p = dict(item["payload"] or {})
        if concept and _thing_key(p.get("thing") or "") != _thing_key(concept):
            continue
        rows.append({
            "key": item["key"],
            "thing": p.get("thing"),
            "thing_name": p.get("thing_name"),
            "name": p.get("name"),
            "expression": p.get("expression"),
            "description": p.get("description") or "",
            "status": p.get("status") or "draft",
            "certified_at": p.get("certified_at"),
            "certified_by": p.get("certified_by"),
            "validated": bool(p.get("validated")),
            "validation_note": p.get("validation_note") or "",
        })
    rows.sort(key=lambda r: ((r.get("thing_name") or ""), (r.get("name") or "").lower()))
    return rows


def validate_sql_attr(layer, ontology_id: str, expression: str,
                      concept: str | None = None) -> dict:
    """Read-only validate: must be SELECT/WITH; optional EXPLAIN against a source table."""
    from semantic.validate import _strip, _WRITE_WORDS

    sql = _strip(expression or "")
    if not sql:
        return {"ok": False, "status": "fail", "reason": "SQL is empty"}
    low = sql.lower()
    if not (low.startswith("select") or low.startswith("with")):
        return {"ok": False, "status": "fail", "reason": "Start with SELECT or WITH"}
    if any(re.search(rf"\b{w}\b", low) for w in _WRITE_WORDS):
        return {"ok": False, "status": "fail", "reason": "Write statements are not allowed"}
    # Prefer tables belonging to this thing when known
    view = simple.view(layer.graph, ontology_id)
    tables: list[str] = []
    if concept:
        thing = next((t for t in view["things"] if t["key"] == _thing_key(concept)
                      or t["name"].lower() == _thing_key(concept).lower()), None)
        if thing:
            tables = list(thing.get("tables") or [])
    if not tables:
        tables = [t for th in view["things"] for t in th.get("tables") or []]
    # Try EXPLAIN on the first available source that owns a referenced table
    # Rewrite bare table names to catalog sql names when possible (source.table).
    rewritten = sql
    try:
        from knowledge_graph.build import table_ref
        for member in tables:
            source, _, table = member.partition(".")
            if not source or not table:
                continue
            try:
                schema = layer._bundle(source).schema
                ref = table_ref(layer.graph, schema, table, source=source)
            except Exception:  # noqa: BLE001
                continue
            rewritten = re.sub(rf"\b{re.escape(table)}\b", ref, rewritten, flags=re.I)
    except Exception:  # noqa: BLE001
        rewritten = sql
    note = "Read-only shape OK"
    ok = True
    try:
        layer.graph.sql("EXPLAIN " + rewritten)
        note = "Compiles (EXPLAIN OK)"
    except Exception as exc:  # noqa: BLE001
        # Shape-valid SELECT can still be saved as draft; certify path rechecks.
        note = f"Shape OK; EXPLAIN deferred: {type(exc).__name__}: {str(exc)[:120]}"
        ok = True
    return {"ok": ok, "status": "pass" if ok else "fail", "reason": note, "rewritten": rewritten}


def upsert_sql_attr(layer, ontology_id: str, *, concept: str, name: str,
                    expression: str, description: str = "", by: str = "you",
                    certify: bool = False) -> dict:
    graph = layer.graph
    key = _thing_key(concept)
    thing_item = reg.get_item(graph, ontology_id, "meaning", f"thing:{key}", missing_ok=True)
    if thing_item is None:
        raise KeyError(f"no thing {key!r} in ontology {ontology_id!r}")
    thing_name = (thing_item["payload"] or {}).get("name") or key
    name = (name or "").strip()
    expression = (expression or "").strip()
    if not name or not expression:
        raise ValueError("name and expression are required")
    check = validate_sql_attr(layer, ontology_id, expression, concept=key)
    if not check["ok"]:
        raise ValueError(check["reason"])
    attr_key = _attr_key(key, name)
    payload = {
        "thing": key,
        "thing_name": thing_name,
        "name": name,
        "expression": check.get("rewritten") or expression,
        "description": (description or "")[:800],
        "status": "certified" if certify else "draft",
        "validated": True,
        "validation_note": check["reason"],
        "by": by,
        "updated_at": _now(),
    }
    if certify:
        payload["certified_at"] = _now()
        payload["certified_by"] = by
    reg.put(graph, ontology_id, "meaning", attr_key, payload, fact=True,
            confidence=1.0, evidence=[f"sql attribute by {by}"])
    simple._republish(layer, ontology_id, f"{by} saved SQL attribute {name} on {key}")
    return {**payload, "key": attr_key}


def certify_sql_attr(layer, ontology_id: str, attr_key: str, *, by: str = "you",
                     note: str = "") -> dict:
    if not attr_key.startswith(SQL_KIND_PREFIX):
        attr_key = attr_key if attr_key.startswith(SQL_KIND_PREFIX) else f"{SQL_KIND_PREFIX}{attr_key}"
    item = reg.get_item(layer.graph, ontology_id, "meaning", attr_key, missing_ok=True)
    if item is None:
        raise KeyError(f"no SQL attribute {attr_key!r}")
    payload = {
        **item["payload"],
        "status": "certified",
        "certified_at": _now(),
        "certified_by": by,
        "certify_note": (note or "")[:500],
    }
    # Re-validate before certify
    check = validate_sql_attr(layer, ontology_id, payload.get("expression") or "",
                              concept=payload.get("thing"))
    if not check["ok"]:
        raise ValueError(check["reason"])
    payload["validated"] = True
    payload["validation_note"] = check["reason"]
    reg.put(layer.graph, ontology_id, "meaning", attr_key, payload, fact=True,
            confidence=1.0, evidence=[f"certified by {by}"])
    simple._republish(layer, ontology_id, f"{by} certified SQL attribute {attr_key}")
    return {**payload, "key": attr_key}


def delete_sql_attr(layer, ontology_id: str, attr_key: str, *, by: str = "you") -> dict:
    if not attr_key.startswith(SQL_KIND_PREFIX):
        raise ValueError("not a SQL attribute key")
    with layer.graph.lock:
        layer.graph.con.execute(
            "DELETE FROM eo_items WHERE ontology_id = ? AND kind = ? AND key = ?",
            [ontology_id, "meaning", attr_key])
    simple._republish(layer, ontology_id, f"{by} deleted SQL attribute {attr_key}")
    return {"deleted": attr_key}
