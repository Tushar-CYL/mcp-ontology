"""The reference terminology repository.

A governed, versioned set of reusable business concepts for an industry
subdomain: each concept has a preferred term, synonyms, a plain definition,
relationships to other concepts, an owner, a provenance source and an approval
status. The repository is read-only platform knowledge; a customer extends it
elsewhere, but these approved concepts stay the standard baseline.

Ontology generation uses it to recognise a discovered thing or field as a known
business concept, attach the approved definition, and mark it as "standard"
knowledge rather than an AI guess.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_DATA = Path(__file__).parent / "data"
DEFAULT = "cpg_personal_care"


@dataclass(frozen=True)
class Concept:
    """One approved business concept."""
    id: str
    term: str
    synonyms: tuple[str, ...]
    definition: str
    relationships: tuple[dict, ...]   # {"predicate": str, "target": concept id}
    owner: str
    source: str            # "standard" here: platform-maintained reference knowledge
    status: str            # "approved"
    domain: str
    function: str
    subdomain: str

    @property
    def names(self) -> tuple[str, ...]:
        """Every word that should resolve to this concept."""
        return (self.term, *self.synonyms)


def _norm(text: str) -> str:
    """Lower-case, keep only letters and digits, collapse runs to single spaces."""
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _key(text: str) -> str:
    """A loose match key: normalised, with a naive singular for each word, so
    'Suppliers', 'supplier' and 'SUPPLIER' all collapse to the same key."""
    words = _norm(text).split()
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


class Repository:
    """A loaded reference repository, with lookups by id, term and subdomain."""

    def __init__(self, meta: dict, concepts: list[Concept], name: str = ""):
        self.name = name
        self.domain = meta.get("domain", "")
        self.function = meta.get("function", "")
        self.subdomain = meta.get("subdomain", "")
        self.version = int(meta.get("version", 1))
        self.source = meta.get("source", "standard")
        self.description = meta.get("description", "")
        self._by_id = {c.id: c for c in concepts}
        self._by_key: dict[str, Concept] = {}
        for c in concepts:
            for name in c.names:
                self._by_key.setdefault(_key(name), c)

    # -- reads ------------------------------------------------------------- #
    def all(self) -> list[Concept]:
        return list(self._by_id.values())

    def get(self, concept_id: str) -> Concept | None:
        return self._by_id.get(concept_id)

    def match(self, term: str) -> Concept | None:
        """The concept a thing or field name refers to, or None. Matches the
        preferred term or any synonym, ignoring case, punctuation and plurals."""
        if not term:
            return None
        return self._by_key.get(_key(term))

    def by_subdomain(self, subdomain: str) -> list[Concept]:
        want = _norm(subdomain)
        return [c for c in self._by_id.values() if _norm(c.subdomain) == want]

    def search(self, query: str) -> list[Concept]:
        """Concepts whose term, synonyms or definition contain the query text."""
        q = _norm(query)
        if not q:
            return []
        out = []
        for c in self._by_id.values():
            hay = _norm(" ".join((c.term, *c.synonyms, c.definition)))
            if q in hay:
                out.append(c)
        return out

    def related(self, concept_id: str) -> list[tuple[str, Concept]]:
        """A concept's relationships resolved to (predicate, target concept)."""
        c = self._by_id.get(concept_id)
        if not c:
            return []
        out = []
        for rel in c.relationships:
            target = self._by_id.get(rel.get("target", ""))
            if target:
                out.append((rel.get("predicate", "related_to"), target))
        return out


def _read(name: str) -> Repository:
    path = _DATA / f"{name}.json"
    if not path.exists():
        from knowledge import chains
        if name in chains.INDUSTRIES:
            meta, raw_concepts = chains.domain_seed(name)
            concepts = [
                Concept(
                    id=c["id"], term=c["term"],
                    synonyms=tuple(c.get("synonyms", [])),
                    definition=c.get("definition", ""),
                    relationships=tuple(c.get("relationships", [])),
                    owner=c.get("owner", ""),
                    source=meta.get("source", "standard"),
                    status="approved",
                    domain=meta.get("domain", ""),
                    function=meta.get("function", ""),
                    subdomain=meta.get("subdomain", ""),
                )
                for c in raw_concepts
            ]
            return Repository(meta, concepts, name=name)
        raise FileNotFoundError(f"no reference repository {name!r} ({path})")
    raw = json.loads(path.read_text(encoding="utf-8"))
    meta = {k: raw.get(k) for k in ("domain", "function", "subdomain", "version",
                                    "source", "description")}
    concepts = [
        Concept(
            id=c["id"], term=c["term"],
            synonyms=tuple(c.get("synonyms", [])),
            definition=c["definition"],
            relationships=tuple(c.get("relationships", [])),
            owner=c.get("owner", ""),
            source=raw.get("source", "standard"),
            status=c.get("status", "approved"),
            domain=raw.get("domain", ""), function=raw.get("function", ""),
            subdomain=raw.get("subdomain", ""),
        )
        for c in raw.get("concepts", [])
    ]
    return Repository(meta, concepts, name=name)


@lru_cache(maxsize=16)
def load(name: str = DEFAULT) -> Repository:
    """Load (and cache) a reference repository by name."""
    return _read(name)


def available() -> list[str]:
    """The repositories that ship with the platform.

    Process files (``*_process.json``) are the activity seed for a domain
    repository, not repositories of their own. The three value chains live in
    :mod:`knowledge.chains` and are listed even though they have no JSON file.
    """
    from knowledge import chains
    names = {p.stem for p in _DATA.glob("*.json") if not p.stem.endswith("_process")}
    names.update(chains.INDUSTRIES)
    return sorted(names)
