"""Ontology tools. Classes and links only — never the SQL executor, never a metric value."""

from __future__ import annotations

from backend.app.mcp import context as ctx


def _view():
    return ctx.ontology_view()


def _ok(data: dict) -> dict:
    return {"ok": True, "data": data, "error": None}


def _err(message: str) -> dict:
    return {"ok": False, "data": None, "error": message}


def resolve_concept(term: str) -> dict:
    try:
        things = _view().get("things") or []
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    needle = (term or "").strip().lower()
    if not needle:
        return _err("term is required")
    exact = [t for t in things if str(t.get("name") or "").lower() == needle]
    # Longer names first so "Formula Ingredient" wins over "Ingredient".
    partial = sorted(
        [t for t in things if needle in str(t.get("name") or "").lower()],
        key=lambda t: len(str(t.get("name") or "")),
        reverse=True,
    )
    hit = (exact or partial or [None])[0]
    alternatives = [t.get("name") for t in partial[:5] if t is not hit]
    if not hit:
        return _ok({"class_id": None, "label": None, "confidence": 0, "alternatives": alternatives})
    return _ok({
        "class_id": hit.get("key") or hit.get("name"),
        "label": hit.get("name"),
        "confidence": 1.0 if exact else 0.6,
        "alternatives": alternatives,
        "records": hit.get("records"),
        "description": hit.get("description") or "",
        "fields": len(hit.get("fields") or []),
    })


def resolve_question(question: str) -> dict:
    """Match a full question to the best published concept (quoted name wins)."""
    try:
        view = _view()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    from ontology.chat import _match_term
    hit = _match_term(view, question)
    if not hit:
        return _ok({"class_id": None, "label": None, "confidence": 0, "alternatives": []})
    name = hit.get("name")
    links = [
        ln for ln in (view.get("links") or [])
        if ln.get("from_thing") == name or ln.get("to_thing") == name
    ]
    return _ok({
        "class_id": hit.get("key") or name,
        "label": name,
        "confidence": 1.0,
        "alternatives": [],
        "records": hit.get("records"),
        "description": hit.get("description") or "",
        "fields": len(hit.get("fields") or []),
        "links": [
            {
                "from": ln.get("from_thing"),
                "to": ln.get("to_thing"),
                "label": ln.get("label") or "",
            }
            for ln in links[:12]
        ],
        "field_rows": [
            {
                "name": f.get("label") or f.get("column"),
                "meaning": f.get("meaning") or f.get("role_label") or "",
                "role": f.get("role_label") or "",
            }
            for f in (hit.get("fields") or [])[:50]
        ],
    })


def expand_synonym(term: str) -> dict:
    resolved = resolve_concept(term)
    if not resolved["ok"]:
        return resolved
    label = (resolved["data"] or {}).get("label") or term
    return _ok({"synonyms": [], "canonical": label})


def get_class_hierarchy(class_id: str) -> dict:
    try:
        view = _view()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    name = None
    for t in view.get("things") or []:
        if class_id in (t.get("key"), t.get("name")):
            name = t.get("name")
            break
    if not name:
        return _err(f"unknown class {class_id}")
    parents, children = [], []
    for link in view.get("links") or []:
        if link.get("to_thing") == name:
            parents.append(link.get("from_thing"))
        if link.get("from_thing") == name:
            children.append(link.get("to_thing"))
    return _ok({"parents": parents[:12], "children": children[:12]})


def validate_constraint(subject: str, predicate: str, object: str) -> dict:  # noqa: A002
    try:
        links = _view().get("links") or []
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    for link in links:
        if link.get("from_thing") == subject and link.get("to_thing") == object:
            return _ok({"valid": True, "reason": link.get("label") or predicate})
    return _ok({"valid": False, "reason": "that link is not in the published ontology"})


def list_concepts(limit: int = 40) -> dict:
    """Published business concepts in this ontology. Names and records only — never SQL values."""
    try:
        view = _view()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    things = list(view.get("things") or [])
    links = list(view.get("links") or [])
    link_n: dict[str, int] = {}
    for link in links:
        for side in (link.get("from_thing"), link.get("to_thing")):
            if side:
                link_n[side] = link_n.get(side, 0) + 1
    cap = max(1, min(int(limit or 40), 80))
    concepts = []
    for thing in things[:cap]:
        name = thing.get("name")
        if not name:
            continue
        concepts.append({
            "label": name,
            "description": (thing.get("description") or "").strip(),
            "fields": len(thing.get("fields") or []),
            "links": link_n.get(name, 0),
            "records": thing.get("records"),
        })
    return _ok({
        "ontology": view.get("name") or ctx.ontology_id(),
        "count": len(things),
        "concepts": concepts,
        "link_count": len(links),
        "truncated": len(things) > cap,
    })


def list_measures_for_concept(class_id: str) -> dict:
    """Names of calculations declared on the concept. Not their values."""
    try:
        view = _view()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    name = class_id
    for t in view.get("things") or []:
        if class_id in (t.get("key"), t.get("name")):
            name = t.get("name")
            break
    ids = [
        c.get("name") or c.get("key")
        for c in (view.get("calculations") or [])
        if c.get("thing") == name
    ]
    return _ok({"metric_ids": [i for i in ids if i][:20]})
