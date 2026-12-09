"""Attach Data ontology things to Process activities after a data-first build.

Precedence for thing descriptions (never overwrites ``by=you``):
customer process / glossary wording > industry standard > AI / engine.

Also writes **typed** ``uses`` / ``produces`` process edges onto each thing
(and as relationship items with ``kind=process``) so the view, map, ask and
MCP can treat Process↔Data links as first-class.
"""

from __future__ import annotations

from knowledge import domain, process, store
from knowledge import customer_process as cp
from knowledge.repository import _key


# Heuristic: table/thing name fragments → process stage id suffix (industry-agnostic).
_HINTS: list[tuple[tuple[str, ...], str]] = [
    (("formula", "ingredient", "trial", "molecule", "target", "innovate", "discover"),
     "innovate|discover|develop"),
    (("protocol", "investigator", "clinical"), "develop"),
    (("supplier", "vendor", "raw_material", "purchase_order", "source"), "source"),
    (("specification", "packaging", "assortment", "plan"), "plan"),
    (("batch", "production_order", "quality", "plant", "deviation", "make", "manufactur"),
     "make"),
    (("claim", "label", "promotion", "markdown", "market", "merchandise"),
     "market|merchandise|regulatory"),
    (("safety_signal", "adverse", "pharmacovigilance", "monitor"), "monitor"),
    (("market_access", "reimburs", "access"), "access"),
    (("customer", "loyalty", "return", "sales_order"), "loyalty|store|digital|understand"),
    (("brand", "category", "banner"), "understand|plan"),
    (("product",), "innovate|merchandise|access|make"),
]


def _stage_suffixes(thing_name: str, tables: list[str]) -> set[str]:
    blob = " ".join([thing_name or "", *tables]).lower().replace("-", "_")
    out: set[str] = set()
    for keys, stages in _HINTS:
        if any(k in blob for k in keys):
            out.update(stages.split("|"))
    return out


def _match_activity(acts: list[dict], thing_name: str, tables: list[str],
                    industry: str) -> dict | None:
    """Best Process activity for a Data thing."""
    by_key = {}
    for a in acts:
        payload = a.get("payload") or a
        names = [payload.get("name", ""), a.get("name", "")] + list(payload.get("synonyms") or [])
        for n in names:
            if n:
                by_key.setdefault(_key(n), a)
    hit = by_key.get(_key(thing_name or ""))
    if hit:
        return hit

    want = _stage_suffixes(thing_name, tables)
    if not want:
        return None
    scored: list[tuple[int, dict]] = []
    for a in acts:
        aid = a.get("id") or ""
        payload = a.get("payload") or a
        stage = (payload.get("stage") or payload.get("name") or "").lower()
        score = 0
        for s in want:
            if aid.endswith(f".stage.{s}") or f".{s}" in aid or s in stage.replace(" ", ""):
                score += 2
            if s in _key(payload.get("name") or ""):
                score += 1
        if score:
            scored.append((score, a))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], x[1].get("id") or ""))
    return scored[0][1]


def _entity_tail(target: str) -> str:
    """``cpg.entity.formula`` → ``formula``."""
    t = (target or "").strip().lower()
    if ".entity." in t:
        return t.split(".entity.", 1)[-1]
    return t.split(".")[-1]


def _predicates_for_thing(activity: dict, thing_name: str, thing_key: str) -> list[str]:
    """Typed predicates from the activity's seed relationships, else default produces."""
    payload = activity.get("payload") or activity
    rels = list(payload.get("relationships") or activity.get("relationships") or [])
    want = {_key(thing_name), _key(thing_key)}
    found: list[str] = []
    for rel in rels:
        pred = (rel.get("predicate") or "").strip().lower()
        if pred not in ("produces", "uses"):
            continue
        tail = _entity_tail(rel.get("target") or "")
        if _key(tail) in want or any(_key(tail) in w or w in _key(tail) for w in want):
            if pred not in found:
                found.append(pred)
    if not found:
        # Inputs listed on the activity → uses; otherwise the activity produces the thing
        inputs = {_key(x) for x in (payload.get("inputs") or [])}
        outputs = {_key(x) for x in (payload.get("outputs") or [])}
        tk = _key(thing_name)
        if tk in inputs or any(tk in i or i in tk for i in inputs):
            found = ["uses"]
        elif tk in outputs or any(tk in o or o in tk for o in outputs):
            found = ["produces"]
        else:
            found = ["produces"]
    return found


def _write_process_edges(graph, ontology_id: str, *, thing_key: str, thing_name: str,
                         activity: dict, predicates: list[str]) -> list[dict]:
    """Persist typed edges on the thing meaning and as relationship rows."""
    from ontology import registry as reg

    mid = activity.get("id") or ""
    mpay = activity.get("payload") or activity
    mname = (mpay.get("name") or activity.get("name") or "").strip()
    stage = mpay.get("stage") or mname
    edges = []
    for pred in predicates:
        edges.append({
            "predicate": pred,
            "activity_id": mid,
            "activity_name": mname,
            "stage": stage,
        })
        # Relationship row: Data thing ↔ process activity (typed verb).
        # from_concept / to_concept stay on Data concepts so the map still works;
        # verb carries produces/uses and process_* fields carry the activity.
        rel_key = f"process:{mid}:{pred}:{thing_key}"
        reg.put(graph, ontology_id, "relationship", rel_key, {
            "from_concept": thing_key,
            "to_concept": thing_key,
            "from": thing_name,
            "to": mname,
            "cardinality": "many-to-one",
            "matched": 1.0,
            "check": "verified",
            "declared": "process",
            "verb": pred,
            "process_activity": mid,
            "process_stage": stage,
            "process_edge": True,
            "kind": "process",
        }, fact=True, confidence=1.0,
            evidence=[f"process {pred}: {mname} ↔ {thing_name}"])
    return edges


def remap(graph, ontology_id: str, repo: str | None, *, progress=None) -> dict:
    """Seed foundation, apply customer process, link things → activities with typed edges."""
    say = progress or (lambda _line: None)
    from ontology import registry as reg

    if not repo:
        return {"repo": None, "activities": 0, "linked": 0, "described": 0, "edges": 0}

    say(f"Seeding Domain + Process for {repo}...")
    domain.ensure_seeded(graph, repo)
    process.ensure_seeded(graph, repo)

    customer_acts = cp.load_activities(graph, ontology_id)
    applied = 0
    if customer_acts:
        say(f"Applying {len(customer_acts)} customer process activit"
            f"{'y' if len(customer_acts) == 1 else 'ies'}...")
        applied = cp.apply_to_repo(graph, repo, customer_acts, by="you")

    acts = process.activities(graph, repo)
    trusted = [a for a in acts if store.is_trusted(a.get("approval_status", "Approved"))]
    if not trusted:
        trusted = acts

    industry = repo.split("_")[0] if repo else ""
    for cand in ("cpg", "pharma", "retail"):
        if repo == cand or repo.startswith(cand):
            industry = cand
            break

    # Clear previous process relationship edges for a clean remap
    with graph.lock:
        graph.con.execute(
            "DELETE FROM eo_items WHERE ontology_id = ? AND kind = 'relationship' "
            "AND key LIKE 'process:%'",
            [ontology_id])

    linked = described = edges_n = 0
    things = [i for i in reg.items(graph, ontology_id, kind="meaning")
              if i["key"].startswith("thing:")]
    for item in things:
        payload = dict(item["payload"] or {})
        thing_key = item["key"][len("thing:"):]
        name = payload.get("name") or thing_key
        tables = list(payload.get("tables") or [])
        match = None
        if payload.get("process_activity"):
            match = next((a for a in trusted if a.get("id") == payload["process_activity"]), None)
        if match is None and payload.get("by") == "you":
            continue
        if match is None:
            match = _match_activity(trusted, name, tables, industry)
        if not match:
            continue

        mid = match.get("id")
        mpay = match.get("payload") or match
        mdef = (mpay.get("definition") or "").strip()
        mname = (mpay.get("name") or match.get("name") or "").strip()

        all_edges: list[dict] = []
        predicates = _predicates_for_thing(match, name, thing_key)
        all_edges.extend(_write_process_edges(
            graph, ontology_id, thing_key=thing_key, thing_name=name,
            activity=match, predicates=predicates))

        # Sibling activities that explicitly uses/produces this entity
        for a in trusted:
            if a.get("id") == mid:
                continue
            ap = a.get("payload") or a
            rels = list(ap.get("relationships") or a.get("relationships") or [])
            for rel in rels:
                pred = (rel.get("predicate") or "").lower()
                if pred not in ("produces", "uses"):
                    continue
                tail = _entity_tail(rel.get("target") or "")
                if _key(tail) not in {_key(name), _key(thing_key)} and _key(name) not in _key(tail):
                    continue
                all_edges.extend(_write_process_edges(
                    graph, ontology_id, thing_key=thing_key, thing_name=name,
                    activity=a, predicates=[pred]))

        edges_n += len(all_edges)
        # De-dupe edges by (predicate, activity_id)
        uniq: dict[tuple, dict] = {}
        for e in all_edges:
            uniq[(e["predicate"], e["activity_id"])] = e
        all_edges = list(uniq.values())

        payload["process_activity"] = mid
        payload["process_stage"] = mpay.get("stage") or mname
        payload["process_edges"] = all_edges
        payload["process_predicate"] = predicates[0] if predicates else "produces"
        payload["process_produces"] = thing_key if any(
            e["predicate"] == "produces" for e in all_edges) else None
        payload["process_uses"] = thing_key if any(
            e["predicate"] == "uses" for e in all_edges) else None

        is_customer = mid.startswith("customer.activity.") or "CUSTOMER_PROVIDED" in list(
            match.get("provenance") or [])
        if payload.get("by") != "you":
            if mdef and payload.get("by") in ("ai", "engine"):
                payload["description"] = mdef
                payload["by"] = "customer" if is_customer else "standard"
                described += 1
            elif mdef and is_customer and payload.get("by") == "standard":
                payload["description"] = mdef
                payload["by"] = "customer"
                described += 1
        reg.put(graph, ontology_id, "meaning", item["key"], payload, fact=True,
                confidence=1.0 if payload.get("by") in ("you", "customer", "standard") else 0.9)
        linked += 1

    say(f"Process remap: {linked} things linked, {described} descriptions updated, "
        f"{edges_n} uses/produces edges")
    return {"repo": repo, "activities": applied, "linked": linked,
            "described": described, "edges": edges_n}
