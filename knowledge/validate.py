"""Validation of a repository's governed knowledge (Phase 5).

Where :func:`knowledge.assemble.validate` checks one generated *proposal*, this
checks the stored Domain + Process knowledge of a repository for the problems a
reviewer needs flagged before publishing:

* **missing definition** - a concept or activity with no meaning (warning);
* **missing / unknown provenance** - nothing says where it came from (error);
* **duplicate term** - two concepts in a layer mean the same word (warning);
* **dangling reference** - a relationship points at an id that does not exist
  (error);
* **self reference** - a concept relates to itself (error);
* **circular relationship** - a cycle in the sequence (`precedes`) or the
  containment predicates; the intentional rework loops (`branches_to`,
  `repeats_to`) are never counted as cycles (warning).

Returns ``{ok, issues, counts}``; ``ok`` is false only when there is an *error*
(warnings do not block). Publishing refuses a repository with errors.
"""

from __future__ import annotations

from knowledge import store

SEVERITIES = ("error", "warning")

# Predicates that must not form a cycle, grouped so inverse pairs are not mixed.
_SEQUENCE = ("precedes",)
_CONTAINMENT = ("contains", "part_of", "belongs_to", "classified_as",
                "derived_from", "sourced_from", "parent_of")
# Never treated as cycles - the process is meant to loop back through these.
_LOOP_OK = ("branches_to", "repeats_to")


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def _term(item: dict) -> str:
    p = item["payload"]
    return p.get("term") or p.get("name") or ""


def _issue(severity, code, layer, cid, message) -> dict:
    return {"severity": severity, "code": code, "layer": layer, "id": cid,
            "message": message}


def _cycle(edges: dict[str, list[str]]) -> list[str] | None:
    """The first cycle (as a list of ids) in a directed graph, or None."""
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {n: WHITE for n in edges}
    stack: list[str] = []

    def walk(node: str) -> list[str] | None:
        colour[node] = GREY
        stack.append(node)
        for nxt in edges.get(node, []):
            if nxt not in colour:          # points outside this edge set
                continue
            if colour[nxt] == GREY:
                return stack[stack.index(nxt):] + [nxt]
            if colour[nxt] == WHITE:
                found = walk(nxt)
                if found:
                    return found
        colour[node] = BLACK
        stack.pop()
        return None

    for node in edges:
        if colour[node] == WHITE:
            found = walk(node)
            if found:
                return found
    return None


def validate_repo(graph, repo: str, layer: str | None = None) -> dict:
    """Validate a repository's stored knowledge. See the module docstring."""
    items = store.items(graph, repo=repo, layer=layer)
    ids = {i["id"] for i in items}
    issues: list[dict] = []

    # per-item checks
    seen_terms: dict[tuple, str] = {}
    for item in items:
        cid, lay = item["id"], item["ontology_layer"]
        if not _norm(item["payload"].get("definition")):
            issues.append(_issue("warning", "missing_definition", lay, cid,
                                 f"{cid} has no definition"))
        prov = item.get("provenance") or []
        if not prov:
            issues.append(_issue("error", "missing_provenance", lay, cid,
                                 f"{cid} has no provenance"))
        else:
            for p in prov:
                if p not in store.PROVENANCE:
                    issues.append(_issue("error", "unknown_provenance", lay, cid,
                                         f"{cid} has unknown provenance {p!r}"))
        term = _norm(_term(item))
        if term:
            key = (lay, term)
            if key in seen_terms:
                issues.append(_issue("warning", "duplicate_term", lay, cid,
                                     f"{cid} repeats the term {term!r} (also {seen_terms[key]})"))
            else:
                seen_terms[key] = cid
        for rel in item["relationships"]:
            target = rel.get("target")
            if target == cid:
                issues.append(_issue("error", "self_reference", lay, cid,
                                     f"{cid} relates to itself ({rel.get('predicate')})"))
            elif target and target not in ids:
                issues.append(_issue("error", "dangling_reference", lay, cid,
                                     f"{cid} {rel.get('predicate')} -> missing {target!r}"))

    # cycle checks (per predicate group, across the whole repo)
    for name, group in (("sequence", _SEQUENCE), ("containment", _CONTAINMENT)):
        edges: dict[str, list[str]] = {i["id"]: [] for i in items}
        for item in items:
            for rel in item["relationships"]:
                if rel.get("predicate") in group and rel.get("target") in ids:
                    edges[item["id"]].append(rel["target"])
        cyc = _cycle(edges)
        if cyc:
            issues.append(_issue("warning", f"circular_{name}", None, None,
                                 f"circular {name} relationship: {' -> '.join(cyc)}"))

    counts = {s: sum(1 for i in issues if i["severity"] == s) for s in SEVERITIES}
    return {"ok": counts["error"] == 0, "issues": issues, "counts": counts}
