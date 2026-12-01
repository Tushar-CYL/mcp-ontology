"""Customer business knowledge: an organisation's own terms and definitions.

This is the second knowledge input (alongside the platform's standard reference
repository and the technical data). A customer uploads a glossary — their own
process terms, product names and definitions — and those meanings override the
generic industry ones, because a company's own definition of a word wins over
the standard. Customer terms are stored per ontology (never mixed into the
shared platform repository) and carry the provenance 'customer'.
"""

from __future__ import annotations

import re

from knowledge.repository import _key

KIND = "customer_term"
MAX_DEFINITION = 600


def parse_glossary(text: str) -> list[dict]:
    """Parse a plain-text glossary into {term, synonyms, definition}.

    Accepted, forgiving formats (one entry per line; blank lines and lines
    starting with '#' are ignored):

        Term | synonym a, synonym b | The definition.
        Term (synonym a, synonym b): The definition.
        Term: The definition.
        Term — The definition.
    """
    out: list[dict] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        term = definition = ""
        synonyms: list[str] = []
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            term = parts[0]
            if len(parts) > 2:
                synonyms = [s.strip() for s in parts[1].split(",") if s.strip()]
                definition = parts[2]
            elif len(parts) == 2:
                definition = parts[1]
        else:
            # Split term from definition on the first ':' , '—' , '–' or ' - '
            # (a space after the dash, so hyphenated words stay intact).
            m = re.split(r"\s*:\s+|\s+[—–]\s+|\s+-\s+", line, maxsplit=1)
            if len(m) < 2:
                continue
            term, definition = m[0].strip(), m[1].strip()
            paren = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", term)
            if paren:
                term = paren.group(1).strip()
                synonyms = [s.strip() for s in paren.group(2).split(",") if s.strip()]
        if not term or not definition:
            continue
        key = _key(term)
        if key in seen:
            continue
        seen.add(key)
        out.append({"term": term, "synonyms": synonyms,
                    "definition": definition[:MAX_DEFINITION].strip()})
    return out


class Glossary:
    """A loaded set of customer terms, matched the same way as the repository."""

    def __init__(self, terms: list[dict]):
        self._terms = terms
        self._by_key: dict[str, dict] = {}
        for t in terms:
            for name in (t["term"], *t.get("synonyms", [])):
                self._by_key.setdefault(_key(name), t)

    def all(self) -> list[dict]:
        return list(self._terms)

    def match(self, term: str) -> dict | None:
        if not term:
            return None
        return self._by_key.get(_key(term))


# ---------------------------------------------------------------- per-ontology store
def store(graph, ontology_id: str, terms: list[dict], by: str = "you") -> int:
    """Save (replacing) the customer glossary for an ontology. Returns the count."""
    from ontology import registry as reg
    reg.get(graph, ontology_id)
    with graph.lock:                                          # replace the old glossary
        graph.con.execute("DELETE FROM eo_items WHERE ontology_id = ? AND kind = ?",
                          [ontology_id, KIND])
    for t in terms:
        reg.put(graph, ontology_id, KIND, _key(t["term"]),
                {**t, "by": by}, fact=True)
    return len(terms)


def load(graph, ontology_id: str) -> Glossary:
    """The customer glossary stored for an ontology (empty if none)."""
    from ontology import registry as reg
    terms = [i["payload"] for i in reg.items(graph, ontology_id, kind=KIND)]
    return Glossary(terms)
