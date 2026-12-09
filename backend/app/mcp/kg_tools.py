"""Knowledge-graph tools. Links and short paths only. Never defines a metric."""

from __future__ import annotations

from collections import deque

from backend.app.mcp import context as ctx

MAX_HOPS = 4


def _ok(data: dict) -> dict:
    return {"ok": True, "data": data, "error": None}


def _err(message: str) -> dict:
    return {"ok": False, "data": None, "error": message}


def _graph():
    view = ctx.ontology_view()
    edges = []
    for link in view.get("links") or []:
        edges.append({
            "from": link.get("from_thing"),
            "to": link.get("to_thing"),
            "label": link.get("label") or "",
            "source": "ontology",
        })
    return edges


def find_entity(name: str, type: str | None = None) -> dict:  # noqa: A002
    needle = (name or "").strip().lower()
    if not needle:
        return _err("name is required")
    try:
        edges = _graph()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    names = []
    for edge in edges:
        for side in (edge["from"], edge["to"]):
            if side and needle in str(side).lower() and side not in names:
                if type and type.lower() not in str(side).lower():
                    continue
                names.append(side)
    if not names:
        return _ok({"entity_id": None, "type": type, "canonical_name": None, "source": "ontology"})
    return _ok({
        "entity_id": names[0],
        "type": type or "concept",
        "canonical_name": names[0],
        "source": "ontology",
    })


def get_neighbors(entity_id: str, depth: int = 1) -> dict:
    depth = int(depth or 1)
    if depth > 2:
        return _err("depth is capped at 2")
    if depth < 1:
        return _err("depth must be at least 1")
    try:
        edges = _graph()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    seen = {entity_id}
    frontier = {entity_id}
    kept = []
    for _ in range(depth):
        nxt = set()
        for edge in edges:
            if edge["from"] in frontier or edge["to"] in frontier:
                kept.append(edge)
                nxt.add(edge["from"])
                nxt.add(edge["to"])
        frontier = nxt - seen
        seen |= nxt
    nodes = [{"id": n} for n in sorted(x for x in seen if x)]
    return _ok({"nodes": nodes[:40], "edges": kept[:40]})


def shortest_path(from_id: str, to_id: str, max_hops: int = 4) -> dict:
    hops = int(max_hops or 4)
    if hops > MAX_HOPS:
        return _err("max_hops cannot exceed 4")
    try:
        edges = _graph()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    adj: dict[str, list[str]] = {}
    for edge in edges:
        adj.setdefault(edge["from"], []).append(edge["to"])
        adj.setdefault(edge["to"], []).append(edge["from"])
    queue = deque([(from_id, [from_id])])
    visited = {from_id}
    while queue:
        node, path = queue.popleft()
        if len(path) - 1 > hops:
            continue
        if node == to_id:
            return _ok({"path": path, "confidence": 1.0 if len(path) <= 3 else 0.7})
        for nxt in adj.get(node, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, path + [nxt]))
    return _ok({"path": [], "confidence": 0})


def graph_rag_search(query: str, k: int = 10) -> dict:
    """Name match over published concepts. Embeddings stay in Postgres; this does not add a second vector store."""
    k = max(1, min(int(k or 10), 10))
    try:
        things = ctx.ontology_view().get("things") or []
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])
    needle = (query or "").lower()
    chunks = []
    for thing in things:
        blob = f"{thing.get('name')} {thing.get('description') or ''}".lower()
        if any(w in blob for w in needle.split() if len(w) > 2):
            chunks.append({
                "text": f"{thing.get('name')}: {thing.get('description') or ''}"[:240],
                "source": thing.get("name"),
                "score": 1.0,
            })
    return _ok({"chunks": chunks[:k], "sources": [c["source"] for c in chunks[:k]], "scores": [c["score"] for c in chunks[:k]]})


def resolve_entity_across_sources(name: str) -> dict:
    found = find_entity(name)
    if not found["ok"]:
        return found
    data = found["data"] or {}
    if not data.get("canonical_name"):
        return _ok({"clusters": []})
    return _ok({"clusters": [{"canonical": data["canonical_name"], "sources": ["ontology"]}]})
