"""The Domain ontology layer: reusable business *concepts* and their meanings.

This is the governed, team-editable form of the embedded reference terminology.
The platform ships the concepts as JSON (``knowledge/data/<name>.json``); this
module seeds them into the governed :mod:`knowledge.store` under the ``DOMAIN``
layer, where a team can add, edit, approve and version them.

``knowledge.repository`` remains the fast, read-only, in-memory view of the
*shipped* JSON (used while building an ontology to recognise a thing by name).
This module is the *writable* layer on top: once seeded, the store is the system
of record, and a team's edits win over the shipped text.
"""

from __future__ import annotations

import json
from pathlib import Path

from knowledge import store
from knowledge.repository import DEFAULT, _key, available  # noqa: F401 (re-export)

LAYER = "DOMAIN"
_DATA = Path(__file__).parent / "data"


def _read_seed(name: str) -> tuple[dict, list[dict]]:
    """The raw (meta, concepts) of a shipped domain seed file."""
    path = _DATA / f"{name}.json"
    if not path.exists():
        from knowledge import chains
        if name in chains.INDUSTRIES:
            return chains.domain_seed(name)
        raise FileNotFoundError(f"no domain seed {name!r} ({path})")
    raw = json.loads(path.read_text(encoding="utf-8"))
    meta = {k: raw.get(k) for k in ("domain", "function", "subdomain",
                                    "version", "source", "description")}
    return meta, list(raw.get("concepts", []))


def seed(graph, name: str = DEFAULT) -> dict:
    """Load a shipped domain seed into the store's DOMAIN layer (idempotent).

    Each concept is inserted Approved with provenance ``PLATFORM_REFERENCE``;
    a concept a team already edited is left untouched. Returns the seed summary
    plus the repository name used as the store key.
    """
    meta, concepts = _read_seed(name)
    prepared = [{
        "id": c["id"],
        "term": c["term"],
        "synonyms": c.get("synonyms", []),
        "definition": c.get("definition", ""),
        "owner": c.get("owner", ""),
        "kind": c.get("kind", "concept"),
        "order": c.get("order", 0),
        "stage_id": c.get("stage_id", ""),
        "relationships": c.get("relationships", []),
        "provenance": ["PLATFORM_REFERENCE"],
    } for c in concepts]
    out = store.seed(graph, name, LAYER, name, prepared,
                     version=int(meta.get("version", 1)))
    out["repo"] = name
    return out


def ensure_seeded(graph, name: str = DEFAULT) -> None:
    """Seed the domain layer only if it is empty for this repository."""
    if not store.items(graph, repo=name, layer=LAYER):
        seed(graph, name)


# -- reads -------------------------------------------------------------------- #
def concepts(graph, repo: str = DEFAULT, status: str | None = None) -> list[dict]:
    return store.items(graph, repo=repo, layer=LAYER, status=status)


def get(graph, repo: str, cid: str) -> dict | None:
    return store.get(graph, repo, LAYER, cid)


def search(graph, repo: str, query: str) -> list[dict]:
    return store.search(graph, repo, query, layer=LAYER)


class Matcher:
    """Resolve a discovered thing or field name to a Domain concept, matching
    the preferred term or any synonym, ignoring case, punctuation and plurals.
    Built from the *governed* concepts (a team's edits included)."""

    def __init__(self, concepts: list[dict]):
        self._by_id = {c["id"]: c for c in concepts}
        self._by_key: dict[str, dict] = {}
        for c in concepts:
            payload = c.get("payload", {})
            names = [payload.get("term", "")] + list(payload.get("synonyms", []))
            for name in names:
                if name:
                    self._by_key.setdefault(_key(name), c)

    def match(self, term: str) -> dict | None:
        if not term:
            return None
        return self._by_key.get(_key(term))

    def get(self, cid: str) -> dict | None:
        return self._by_id.get(cid)


def matcher(graph, repo: str = DEFAULT, *, trusted_only: bool = True) -> Matcher:
    """A name matcher over a repository's Domain concepts. By default only
    trusted (Approved/Published) concepts are used for recognition."""
    rows = concepts(graph, repo)
    if trusted_only:
        rows = [c for c in rows if store.is_trusted(c["approval_status"])]
    return Matcher(rows)


# -- writes (thin, typed pass-throughs so callers need not know the layer) ----- #
def create(graph, repo: str, cid: str, *, term: str, definition: str = "",
           synonyms: list[str] | None = None, owner: str = "",
           relationships=None, provenance=None, status: str = "Draft",
           confidence: float = 1.0, by: str = "platform") -> dict:
    payload = {"term": term, "synonyms": list(synonyms or []),
               "definition": definition, "owner": owner}
    return store.create(graph, repo, LAYER, cid, payload=payload,
                        provenance=provenance or ["HUMAN_CURATED"],
                        relationships=relationships, status=status,
                        confidence=confidence, owner=owner, by=by)


def update(graph, repo: str, cid: str, *, by: str, **fields) -> dict:
    """Edit a concept. Pass term/definition/synonyms/owner to change payload
    fields, or relationships/confidence/provenance directly."""
    payload_keys = {"term", "definition", "synonyms", "owner"}
    payload = {k: fields.pop(k) for k in list(fields) if k in payload_keys}
    return store.update(graph, repo, LAYER, cid, by=by,
                        payload=payload or None, **fields)


def set_status(graph, repo: str, cid: str, status: str, *, by: str, note: str = "") -> dict:
    return store.set_status(graph, repo, LAYER, cid, status, by=by, note=note)


def delete(graph, repo: str, cid: str, *, by: str = "platform") -> bool:
    return store.delete(graph, repo, LAYER, cid, by=by)
