"""DRY / rule-of-three: find near-duplicate things and suggest an interface.

When three (or more) things share ≥70% of their field labels and link
neighbors, propose one shared contract instead of letting twin types multiply.
High-overlap pairs with similar names get a merge hint.
"""

from __future__ import annotations

import re
from itertools import combinations

from ontology import interfaces as ifaces
from ontology import registry as reg

# Rule of three: promote to interface when this many share the shape.
MIN_CLUSTER = 3
# Jaccard on field labels ∪ link neighbors.
SHAPE_THRESHOLD = 0.70
# Stronger overlap + similar names → merge hint (still not auto-merge).
MERGE_THRESHOLD = 0.85


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "thing"


def _norm_label(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _name_tokens(text: str) -> set[str]:
    """Split CamelCase / snake / spaces into comparable tokens."""
    raw = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(text or ""))
    raw = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", raw)
    return {t for t in re.findall(r"[a-z0-9]+", raw.lower()) if t}


def _name_overlap(a: str, b: str) -> float:
    ta, tb = _name_tokens(a), _name_tokens(b)
    score = _jaccard(ta, tb)
    # Also credit shared prefix (Customer / CustomerAccount).
    al, bl = str(a).lower(), str(b).lower()
    if al and bl:
        n = 0
        for x, y in zip(al, bl):
            if x != y:
                break
            n += 1
        prefix = n / max(len(al), len(bl))
        score = max(score, prefix)
    return score


def shape_of(thing: dict, links: list[dict]) -> set[str]:
    """Comparable tokens: field labels/columns + neighbor thing names."""
    out: set[str] = set()
    for f in thing.get("fields") or []:
        for raw in (f.get("label"), f.get("column"), f.get("role")):
            n = _norm_label(raw)
            if n and n not in ("unchecked", "verified", "conflict"):
                out.add(f"f:{n}")
    name = thing.get("name") or thing.get("key") or ""
    for link in links or []:
        a, b = link.get("from_thing"), link.get("to_thing")
        if a == name and b:
            out.add(f"n:{_norm_label(b)}")
        elif b == name and a:
            out.add(f"n:{_norm_label(a)}")
    return out


def pair_score(shape_a: set[str], shape_b: set[str]) -> float:
    return _jaccard(shape_a, shape_b)


def _shared_tokens(shapes: list[set[str]]) -> tuple[list[str], list[str]]:
    if not shapes:
        return [], []
    common = set.intersection(*shapes) if len(shapes) > 1 else set(shapes[0])
    fields = sorted(t[2:] for t in common if t.startswith("f:"))
    neighbors = sorted(t[2:] for t in common if t.startswith("n:"))
    return fields, neighbors


def _propose_name(things: list[dict]) -> str:
    names = [str(t.get("name") or t.get("key") or "") for t in things]
    tokens = [set(re.findall(r"[A-Za-z][A-Za-z0-9]*", n)) for n in names if n]
    if tokens:
        shared = set.intersection(*tokens)
        # Drop tiny glue words
        shared = {w for w in shared if len(w) > 2 and w.lower() not in {
            "the", "and", "for", "with", "from"}}
        if shared:
            stem = sorted(shared, key=lambda w: (-len(w), w.lower()))[0]
            return f"{stem}Like"
    return f"{names[0]}Like" if names else "SharedLike"


def _already_share_interface(keys: list[str], by_thing: dict[str, set[str]]) -> str | None:
    if not keys:
        return None
    common = set(by_thing.get(keys[0], set()))
    for k in keys[1:]:
        common &= by_thing.get(k, set())
    return sorted(common)[0] if common else None


def suggest_from_view(view: dict, *, threshold: float = SHAPE_THRESHOLD,
                     min_cluster: int = MIN_CLUSTER,
                     merge_threshold: float = MERGE_THRESHOLD) -> list[dict]:
    """Return DRY suggestions from an ontology view (no side effects)."""
    things = list(view.get("things") or [])
    links = list(view.get("links") or [])
    ifaces_rows = list(view.get("interfaces") or [])
    by_thing: dict[str, set[str]] = {}
    for iface in ifaces_rows:
        for t in iface.get("implements") or []:
            by_thing.setdefault(t, set()).add(iface.get("key") or "")

    shapes = {t["key"]: shape_of(t, links) for t in things}
    by_key = {t["key"]: t for t in things}
    keys = [t["key"] for t in things if shapes.get(t["key"])]

    suggestions: list[dict] = []
    seen_clusters: set[frozenset[str]] = set()

    # Clusters for rule-of-three interface suggestions
    for seed in keys:
        members = [seed]
        for other in keys:
            if other == seed:
                continue
            if pair_score(shapes[seed], shapes[other]) >= threshold:
                members.append(other)
        members = sorted(set(members))
        if len(members) < min_cluster:
            continue
        cluster = frozenset(members)
        if cluster in seen_clusters:
            continue
        seen_clusters.add(cluster)
        covered = _already_share_interface(members, by_thing)
        if covered:
            continue
        member_things = [by_key[k] for k in members]
        member_shapes = [shapes[k] for k in members]
        fields, neighbors = _shared_tokens(member_shapes)
        # Average pairwise score for the cluster
        pairs = list(combinations(members, 2))
        avg = (sum(pair_score(shapes[a], shapes[b]) for a, b in pairs) / len(pairs)
               if pairs else 0.0)
        name = _propose_name(member_things)
        suggestions.append({
            "id": f"iface:{_slug(name)}:{'-'.join(members)}",
            "kind": "interface",
            "score": round(avg, 3),
            "things": [{"key": t["key"], "name": t["name"]} for t in member_things],
            "shared_fields": fields[:24],
            "shared_links": neighbors[:12],
            "proposed_interface": name,
            "reason": (
                f"{len(members)} things share ≥{int(threshold * 100)}% fields/links "
                "(rule of three) — define one interface instead of twin types."),
        })

    # Pairwise merge hints (high shape + name overlap), skip if already clustered
    clustered_keys = set().union(*seen_clusters) if seen_clusters else set()
    for a, b in combinations(keys, 2):
        if a in clustered_keys and b in clustered_keys:
            # Still allow merge hint inside a cluster? Prefer interface. Skip.
            continue
        score = pair_score(shapes[a], shapes[b])
        if score < merge_threshold:
            continue
        name_score = _name_overlap(by_key[a]["name"], by_key[b]["name"])
        if name_score < 0.4:
            continue
        covered = _already_share_interface([a, b], by_thing)
        if covered:
            continue
        fields, neighbors = _shared_tokens([shapes[a], shapes[b]])
        suggestions.append({
            "id": f"merge:{a}:{b}",
            "kind": "merge",
            "score": round(score, 3),
            "things": [{"key": a, "name": by_key[a]["name"]},
                       {"key": b, "name": by_key[b]["name"]}],
            "shared_fields": fields[:24],
            "shared_links": neighbors[:12],
            "proposed_interface": None,
            "reason": (
                f"{by_key[a]['name']} and {by_key[b]['name']} look like the same "
                f"type ({int(score * 100)}% shape, similar names). Merge or share "
                "an interface."),
        })

    suggestions.sort(key=lambda s: (-s["score"], s["kind"], s["id"]))
    return suggestions


def suggest(graph, ontology_id: str, **kwargs) -> list[dict]:
    from ontology import simple
    view = simple.view(graph, ontology_id)
    return suggest_from_view(view, **kwargs)


def apply_interface(graph, ontology_id: str, *, name: str, thing_keys: list[str],
                    properties: list | None = None, by: str = "you") -> dict:
    """Create the suggested interface (or reuse) and implement every thing."""
    name = str(name or "").strip()
    if not name:
        raise ifaces.InterfaceError("name the interface to create")
    keys = [str(k).strip() for k in thing_keys if str(k).strip()]
    if len(keys) < 2:
        raise ifaces.InterfaceError("pick at least two things to implement it")
    # Reuse existing interface with the same name when present
    existing = None
    try:
        existing = ifaces.get(graph, ontology_id, name)
    except KeyError:
        existing = None
    if existing:
        iface = existing
        if not iface["locked"] and properties:
            iface = ifaces.update(graph, ontology_id, iface["key"],
                                  properties=properties, by=by)
    else:
        iface = ifaces.create(graph, ontology_id, name,
                              description="Suggested by DRY / rule of three",
                              properties=properties or [], by=by)
    implemented = []
    for key in keys:
        if key in (iface.get("implements") or []):
            implemented.append(key)
            continue
        out = ifaces.implement(graph, ontology_id, key, iface["key"], by=by)
        implemented.append(out["thing"])
    return {"interface": ifaces.get(graph, ontology_id, iface["key"]),
            "implemented": implemented}
