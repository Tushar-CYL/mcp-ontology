"""Three-layer assembly and tagging (Phase 3, step 2).

Given a built **Data** ontology (``ontology.simple.view``) and the **Domain** and
**Process** knowledge retrieved for a scope, this combines them into one tagged
structure. Every concept carries:

* ``ontology_layer``  - DATA / DOMAIN / PROCESS;
* ``provenance``      - one or more sources (a list);
* ``approval_status`` - the governed status of the knowledge behind it;
* ``classification``  - how the data and the knowledge relate (below);
* typed, directional relationships with confidence;
* its technical mapping (the tables / records behind it) and evidence.

Classifications (the build plan's "distinguish" list):

* ``approved_existing`` - a data thing matches trusted Domain knowledge and its
  meaning came from that knowledge or a person;
* ``conflict``          - it matches, but a customer meaning differs from the
  standard: both are shown, a person decides (never silently merged);
* ``possible_match``    - it matches a known concept by name, but its meaning is
  still only an AI/engine guess to confirm;
* ``ai_inferred``       - a data thing with no known concept, named by the AI;
* ``data_only``         - structure present in the data, not in the standard;
* ``unresolved``        - a concept the standard expects, not seen in the data.

Nothing here writes to the store: assembly is a *proposal* a person reviews.
"""

from __future__ import annotations

from knowledge import domain, store

CLASSIFICATIONS = ("approved_existing", "conflict", "possible_match",
                   "ai_inferred", "data_only", "unresolved")

# How a data thing's "by" tag maps to a provenance source.
_BY_PROVENANCE = {
    "standard": "PLATFORM_REFERENCE",
    "customer": "CUSTOMER_PROVIDED",
    "you": "HUMAN_CURATED",
    "ai": "AI_INFERRED",
    "engine": "TECHNICAL_SCHEMA",
    "metadata": "TECHNICAL_SCHEMA",
}


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def _classify(data_by: str, same_meaning: bool) -> str:
    if data_by in ("you", "standard"):
        return "approved_existing"
    if data_by == "customer":
        return "approved_existing" if same_meaning else "conflict"
    return "possible_match"            # ai / engine / metadata guess that matched


def _provenance(data_by: str, *, from_concept: bool, in_data: bool) -> list[str]:
    out: list[str] = []
    if from_concept:
        out.append("PLATFORM_REFERENCE")
    tag = _BY_PROVENANCE.get(data_by)
    if tag and tag not in out:
        out.append(tag)
    if in_data and "TECHNICAL_SCHEMA" not in out:
        out.append("TECHNICAL_SCHEMA")
    return out or ["AI_INFERRED"]


def assemble(graph, view: dict, retrieved: dict) -> dict:
    """Combine a data ontology view with retrieved Domain/Process knowledge.

    ``view`` is ``ontology.simple.view(...)``; ``retrieved`` is
    ``knowledge.retrieve.retrieve(...)``. Returns the tagged three-layer
    proposal with a summary.
    """
    concepts_by_id = {c["id"]: c for c in retrieved["domain"]}
    matcher = domain.Matcher(retrieved["domain"])
    things = view.get("things", [])

    # Data links grouped by the thing they start from, so we can attach the
    # record-level (DATA) relationships to the right concept.
    links_from: dict[str, list[dict]] = {}
    for link in view.get("links", []):
        links_from.setdefault(link["from_thing"], []).append(link)

    out_concepts: list[dict] = []
    matched_ids: set[str] = set()

    for thing in things:
        hit = matcher.match(thing["name"])
        data_by = thing.get("by", "engine")
        data_def = thing.get("description", "")
        if hit:
            matched_ids.add(hit["id"])
            concept_def = hit["payload"].get("definition", "")
            same = _norm(data_def) == _norm(concept_def) or not data_def
            classification = _classify(data_by, same)
            layer = "DOMAIN"
            rels = list(hit["relationships"])
            approval = hit["approval_status"]
            label = hit["payload"].get("term", thing["name"])
            cid = hit["id"]
        else:
            classification = "ai_inferred" if data_by == "ai" else "data_only"
            layer = "DATA"
            rels = []
            approval = "Draft"
            concept_def = ""
            label = thing["name"]
            cid = f"data:{thing['key']}"

        data_links = [{
            "predicate": link.get("verb") or "links_to",
            "target": link["to_thing"],
            "direction": "outgoing",
            "confidence": float(link.get("match") or 0.0) if link.get("match") is not None else 0.5,
            "cardinality": link.get("cardinality"),
            "layer": "DATA",
        } for link in links_from.get(thing["name"], [])]

        out_concepts.append({
            "id": cid,
            "label": label,
            "ontology_layer": layer,
            "classification": classification,
            "provenance": _provenance(data_by, from_concept=bool(hit), in_data=True),
            "approval_status": approval,
            "definition": data_def or concept_def,
            "standard_definition": concept_def if hit else None,
            "by": data_by,
            "in_data": True,
            "tables": thing.get("tables", []),
            "records": thing.get("records", 0),
            "relationships": [{**r, "layer": "DOMAIN"} for r in rels] + data_links,
            "evidence": [f"{thing.get('records', 0)} records in {', '.join(thing.get('tables', []))}"]
            if thing.get("tables") else [],
        })

    # Domain concepts the standard expects but the data did not show.
    for cid, concept in concepts_by_id.items():
        if cid in matched_ids:
            continue
        out_concepts.append({
            "id": cid,
            "label": concept["payload"].get("term", cid),
            "ontology_layer": "DOMAIN",
            "classification": "unresolved",
            "provenance": ["PLATFORM_REFERENCE"],
            "approval_status": concept["approval_status"],
            "definition": concept["payload"].get("definition", ""),
            "standard_definition": concept["payload"].get("definition", ""),
            "by": "standard",
            "in_data": False,
            "tables": [],
            "records": 0,
            "relationships": [{**r, "layer": "DOMAIN"} for r in concept["relationships"]],
            "evidence": [],
        })

    # The Process layer: activities, with which of their outputs/inputs are
    # grounded in the data (a produced/used concept that was matched).
    process_out = []
    for activity in retrieved.get("process", []):
        payload = activity["payload"]
        grounded = [r["target"] for r in activity["relationships"]
                    if r["predicate"] in ("produces", "uses") and r["target"] in matched_ids]
        process_out.append({
            "id": activity["id"],
            "label": payload.get("name", activity["id"]),
            "ontology_layer": "PROCESS",
            "classification": "approved_existing",
            "provenance": activity["provenance"],
            "approval_status": activity["approval_status"],
            "stage": payload.get("stage", ""),
            "definition": payload.get("definition", ""),
            "relationships": [{**r, "layer": "PROCESS"} for r in activity["relationships"]],
            "grounded_in_data": grounded,
            "in_data": bool(grounded),
        })

    summary = _summarise(out_concepts, process_out, concepts_by_id, matched_ids)
    return {"repo": retrieved.get("repo"), "concepts": out_concepts,
            "process": process_out, "flow": retrieved.get("flow"),
            "summary": summary}


def _summarise(concepts, process, concepts_by_id, matched_ids) -> dict:
    by_class: dict[str, int] = {}
    by_layer: dict[str, int] = {}
    for c in concepts + process:
        by_class[c["classification"]] = by_class.get(c["classification"], 0) + 1
        by_layer[c["ontology_layer"]] = by_layer.get(c["ontology_layer"], 0) + 1
    total_domain = len(concepts_by_id)
    grounded = len(matched_ids)
    return {
        "by_classification": by_class,
        "by_layer": by_layer,
        "domain_concepts": total_domain,
        "domain_grounded": grounded,
        "grounded_pct": round(grounded / total_domain * 100) if total_domain else None,
        "needs_review": by_class.get("conflict", 0) + by_class.get("possible_match", 0),
    }


def validate(doc: dict) -> dict:
    """Structural checks on an assembled proposal, before it is shown or saved.
    Returns ``{ok, errors}`` - a failing doc is a bug in generation, not data."""
    errors: list[str] = []
    seen: set[str] = set()
    for i, c in enumerate(doc.get("concepts", []) + doc.get("process", [])):
        where = c.get("id") or f"#{i}"
        if not c.get("id"):
            errors.append(f"concept {where} has no id")
        elif c["id"] in seen:
            errors.append(f"duplicate id {c['id']}")
        else:
            seen.add(c["id"])
        if not c.get("label"):
            errors.append(f"{where} has no label")
        if c.get("ontology_layer") not in store.LAYERS:
            errors.append(f"{where} has bad layer {c.get('ontology_layer')!r}")
        if c.get("classification") not in CLASSIFICATIONS:
            errors.append(f"{where} has bad classification {c.get('classification')!r}")
        prov = c.get("provenance")
        if not isinstance(prov, list) or not prov:
            errors.append(f"{where} has no provenance list")
        else:
            for p in prov:
                if p not in store.PROVENANCE:
                    errors.append(f"{where} has unknown provenance {p!r}")
        for rel in c.get("relationships", []):
            if not rel.get("predicate") or not rel.get("target"):
                errors.append(f"{where} has a malformed relationship {rel!r}")
    return {"ok": not errors, "errors": errors}
