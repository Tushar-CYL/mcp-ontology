"""Scope-aware retrieval of reusable knowledge (Phase 3, step 1).

Domain-aware generation must not dump the whole repository or the whole schema
into the model. It picks a **scope** - Industry -> Domain -> Function ->
Subdomain - and retrieves only the Domain concepts and Process activities that
belong to it, as trusted (Approved / Published) knowledge.

The scope tree is read from the shipped foundations' metadata; the knowledge
itself is read from the governed store (so a team's edits are included).
"""

from __future__ import annotations

from knowledge import domain, process, store
from knowledge import repository as kr


def scopes(graph) -> list[dict]:
    """The foundations that can start a domain-aware build, as scope records.

    Each: industry, domain, function, subdomain, the repository key, whether it
    is seeded into the governed store yet, and its concept / activity counts.
    """
    present = {r["repo"]: r for r in store.repositories(graph)}
    out = []
    for name in kr.available():
        meta = kr.load(name)
        # The shipped domain field is the industry (e.g. CPG); the repository
        # key's segment (e.g. personal_care) is the domain within it.
        segment = name[len(_prefix(meta.domain)):].strip("_") if name.lower().startswith(
            _prefix(meta.domain)) else name
        stored = present.get(name, {})
        layers = stored.get("layers", {})
        out.append({
            "repo": name,
            "industry": meta.domain or "",
            "domain": _titles(segment) or meta.subdomain,
            "function": meta.function or "",
            "subdomain": meta.subdomain or "",
            "description": meta.description or "",
            "seeded": name in present,
            "domain_concepts": layers.get("DOMAIN", {}).get("total", 0),
            "process_activities": layers.get("PROCESS", {}).get("total", 0),
        })
    return out


def _prefix(industry: str) -> str:
    return (industry or "").lower().replace(" ", "_") + "_"


def _titles(segment: str) -> str:
    return " ".join(w.capitalize() for w in segment.replace("_", " ").split())


def retrieve(graph, repo: str, *, trusted_only: bool = True,
             relevant_to: list[str] | None = None) -> dict:
    """The Domain concepts and Process activities in scope for a build.

    ``trusted_only`` keeps Approved / Published knowledge (the default - a Draft
    is not fed to generation). ``relevant_to`` is a list of names present in the
    data; when given, Domain concepts are narrowed to those whose term or a
    synonym matches one of them (plus the Process activities that produce or use
    a kept concept), so generation sees the relevant slice, not the whole repo.
    """
    domain.ensure_seeded(graph, repo)
    process.ensure_seeded(graph, repo)
    concepts = domain.concepts(graph, repo)
    activities = process.activities(graph, repo)
    if trusted_only:
        concepts = [c for c in concepts if store.is_trusted(c["approval_status"])]
        activities = [a for a in activities if store.is_trusted(a["approval_status"])]

    if relevant_to is not None:
        matcher = domain.Matcher(concepts)
        kept_ids = set()
        for name in relevant_to:
            hit = matcher.match(name)
            if hit:
                kept_ids.add(hit["id"])
        concepts = [c for c in concepts if c["id"] in kept_ids]
        # keep a process activity if it touches a kept concept, or another kept activity
        def touches(activity):
            for rel in activity["relationships"]:
                if rel["target"] in kept_ids:
                    return True
            return False
        activities = [a for a in activities if touches(a)] if kept_ids else []

    return {"repo": repo, "domain": concepts, "process": activities,
            "flow": process.flow(graph, repo)}
