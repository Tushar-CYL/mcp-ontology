"""Suggested starter questions, generated from the connected dataset.

No fixed example text: the questions are built from the source's own classes
(biggest tables first) and its governed metrics (counts, breakdowns, totals), so
they change with every dataset.
"""

from __future__ import annotations

from backend.app.db.engine import connect

_STOP = {"number", "of", "records", "record"}


def _plural(word: str) -> str:
    if word.endswith("s"):
        return word
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    return word + "s"


def _subject(title: str) -> str:
    words = [w for w in (title or "").split() if w.lower() not in _STOP]
    if not words:
        return "records"
    words[-1] = _plural(words[-1])
    return " ".join(words).strip().lower()


def starters(ontology: str = "cpg") -> list[str]:
    try:
        from backend.app.reports.dynamic import effective_ontology
        ontology = effective_ontology(ontology)
    except Exception:  # noqa: BLE001
        pass
    try:
        with connect() as con:
            classes = con.execute(
                "SELECT label, record_count FROM ontology.ontology_class "
                "WHERE ontology_id = %s ORDER BY record_count DESC NULLS LAST", [ontology]).fetchall()
            mets = con.execute(
                "SELECT name, title, dimension, value_expr FROM semantic.metric_definition "
                "WHERE ontology_id = %s", [ontology]).fetchall()
    except Exception:  # noqa: BLE001
        classes, mets = [], []

    out: list[str] = []
    counts = [m for m in mets if (m["value_expr"] or "").startswith("count")
              or (m["title"] or "").lower().startswith("number of")]
    if counts:
        out.append(f"How many {_subject(counts[0]['title'])} are there?")
    if classes:
        out.append(f"Tell me about {classes[0]['label']}")
    dimmed = [m for m in mets if m["dimension"]]
    if dimmed:
        out.append(f"Show {_subject(dimmed[0]['title'])} by {dimmed[0]['dimension'].replace('_', ' ')}")
    totals = [m for m in mets if (m["title"] or "").startswith(("Total", "Average"))]
    if totals:
        out.append(f"What is the {totals[0]['title'].lower()}?")

    # a second, different table — only if the data has one (no padding text)
    if len(out) < 4 and len(classes) > 1:
        out.append(f"Tell me about {classes[1]['label']}")
    return out[:4]
