"""How well a built ontology fits the industry reference model.

The repository declares the relationships a domain normally has (a Formula
contains Ingredients, a Batch is checked by Quality Checks). Once an ontology is
built from real data, we can compare its proven links to those expectations and
report: which standard relationships are present, which the industry model
expects but the data does not show, and an overall fit. This is a governance
signal, not a verdict — a missing relationship may be fine for a given customer,
but it is worth surfacing for review.
"""

from __future__ import annotations

from knowledge.repository import Repository


def align(view: dict, repo: Repository) -> dict:
    """Compare a simple.view() ontology to a reference repository.

    Returns the concepts matched, the standard relationships expected vs present
    (only counting those whose BOTH ends exist in this ontology), the missing
    ones named in plain words, and a fit percentage.
    """
    things = view.get("things", [])
    links = view.get("links", [])

    concept_thing: dict[str, str] = {}      # concept id -> thing name in this ontology
    for t in things:
        c = repo.match(t["name"])
        if c is not None:
            concept_thing.setdefault(c.id, t["name"])

    pairs = {frozenset((l["from_thing"], l["to_thing"])) for l in links}

    expected = 0
    present = 0
    missing: list[dict] = []
    for c in repo.all():
        if c.id not in concept_thing:
            continue
        for rel in c.relationships:
            target = rel.get("target", "")
            if target not in concept_thing:
                continue                     # the other end is not in this data: not expected here
            expected += 1
            a, b = concept_thing[c.id], concept_thing[target]
            if frozenset((a, b)) in pairs:
                present += 1
            else:
                missing.append({"predicate": rel.get("predicate", "related_to"),
                                "from": a, "to": b,
                                "text": f"{a} {rel.get('predicate', 'related_to').replace('_', ' ')} {b}"})

    return {
        "repository": repo.subdomain or repo.domain,
        "repository_key": repo.name or None,
        "concepts_matched": len(concept_thing),
        "concepts_total": len(repo.all()),
        "links_expected": expected,
        "links_present": present,
        "links_missing": missing,
        "fit_pct": round(100 * present / expected) if expected else None,
    }
