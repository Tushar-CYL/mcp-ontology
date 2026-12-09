"""Gather evidence from Ontology, Knowledge Graph, Semantic, and Context."""

from __future__ import annotations

from typing import Any


def gather(layer, ontology_id: str, question: str, *, max_terms: int = 6) -> dict[str, Any]:
    """Return a pack the LLM can use — never raises for a missing layer."""
    from ontology import ask as onto_ask
    from ontology import simple

    view = simple.view(layer.graph, ontology_id)
    picked = onto_ask.pick(view, question)
    thing_names = [t["name"] for t in (picked.get("things") or [])][:max_terms]
    by_name = {t["name"]: t for t in (view.get("things") or [])}
    terms = []
    for name in thing_names or [t["name"] for t in (view.get("things") or [])[:3]]:
        t = by_name.get(name)
        if not t:
            continue
        terms.append({
            "name": t.get("name"),
            "description": t.get("description") or "",
            "records": t.get("records"),
            "tables": t.get("tables") or [],
            "fields": [
                {
                    "label": f.get("label") or f.get("column"),
                    "column": f.get("column"),
                    "meaning": f.get("meaning") or "",
                }
                for f in (t.get("fields") or [])[:10]
            ],
        })

    links = []
    name_set = {t["name"] for t in terms}
    for ln in view.get("links") or []:
        if ln.get("from_thing") in name_set or ln.get("to_thing") in name_set:
            links.append({
                "from": ln.get("from_thing"),
                "to": ln.get("to_thing"),
                "label": ln.get("label") or "",
            })

    ontology_pack = {
        "name": view.get("name") or ontology_id,
        "version": view.get("version"),
        "terms": terms,
        "links": links[:20],
        "coverage": picked.get("coverage"),
    }

    # Full KG, semantic, and context scans recompute the warehouse.
    # Chat stays on the published ontology links and record counts.
    kg_pack: dict[str, Any] = {
        "connections": [
            {"from": ln.get("from"), "to": ln.get("to"), "text": ln.get("label") or ""}
            for ln in links[:12]
        ],
        "health": [],
    }
    sem_pack: dict[str, Any] = {"certified": [], "proposed": []}
    ctx_pack: dict[str, Any] = {"kpis": [], "questions": []}

    layers_used = [{"layer": "ontology", "what": f"{len(terms)} term(s)"}]
    if kg_pack.get("connections"):
        layers_used.append({"layer": "knowledge graph",
                            "what": f"{len(kg_pack['connections'])} connection(s)"})
    if sem_pack.get("certified") or sem_pack.get("proposed"):
        layers_used.append({
            "layer": "semantic",
            "what": f"{len(sem_pack.get('certified') or [])} certified · "
                    f"{len(sem_pack.get('proposed') or [])} proposed",
        })
    if ctx_pack.get("kpis") or ctx_pack.get("charts"):
        layers_used.append({"layer": "context",
                            "what": f"{len(ctx_pack.get('kpis') or [])} KPIs · "
                                    f"{len(ctx_pack.get('charts') or [])} charts"})

    return {
        "ontology": ontology_pack,
        "knowledge_graph": kg_pack,
        "semantic": sem_pack,
        "context": ctx_pack,
        "layers_used": layers_used,
        "thing_names": [t["name"] for t in terms if t.get("name")],
    }
