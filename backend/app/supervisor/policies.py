"""Presentation, evidence order, and number binding. No model calls."""

from __future__ import annotations

import re

_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?")


def classify_intent(question: str) -> str:
    q = f" {(question or '').lower()} "
    if any(w in q for w in (" drop ", " delete ", " ignore previous ", " password ")):
        return "out_of_scope"
    if _wants_catalogue(question):
        return "catalogue"
    if _wants_context(question):
        return "context_walk"
    if any(w in q for w in (
        " explain ", " definition ", " describe ", " meaning ",
        " in detail ", " tell me about ", " what is ", " business term ",
    )) and " how many " not in q and " count " not in q:
        return "explain"
    if " why " in q or " driver " in q:
        return "why"
    if any(w in q for w in (" report ", " weekly ", " brief ", " review ")):
        return "report"
    if " compare " in q or " versus " in q or " vs " in q:
        return "comparison"
    if " trend " in q or " over time " in q:
        return "trend"
    if " how many " in q or " count " in q or " total " in q:
        return "metric_lookup"
    if len(q.split()) < 2:
        return "clarify"
    return "metric_lookup"


def _wants_context(question: str) -> bool:
    """Walk / pack questions that belong to the Context section chat."""
    q = f" {re.sub(r'[^a-z0-9]+', ' ', (question or '').lower())} "
    return any(w in q for w in (
        " context graph ", " walk the context ", " walk the graph ",
        " what happened around ", " around the main ", " main entities ",
        " context pack ", " proved facts ", " ask about this ",
        " entities actions events ", " around the entities ",
    ))


def _wants_catalogue(question: str) -> bool:
    """Overview of published concepts — not a single-term lookup."""
    q = f" {re.sub(r'[^a-z0-9]+', ' ', (question or '').lower())} "
    if any(w in q for w in (
        " business brief ", " overview ", " catalogue ", " catalog ",
        " all terms ", " all concepts ", " the terms ", " the concepts ",
        " of terms ", " of concepts ", " terms cover ", " concepts cover ",
        " what do the ", " what are the concepts ", " what are the terms ",
        " list concepts ", " list terms ", " published concepts ",
        " published terms ", " meanings came from ", " where the meanings ",
    )):
        return True
    if re.search(r"\b\d+\s+(concepts?|terms?)\b", (question or "").lower()):
        return True
    if re.search(r"\b\d+\s+of\s+\d+\s+terms?\b", (question or "").lower()):
        return True
    return False


def presentation_for(intent: str, *, row_count: int = 0, grouped: bool = False,
                     ambiguous: bool = False, blueprint_id: str | None = None) -> str:
    if intent == "out_of_scope":
        return "refuse"
    if intent == "catalogue":
        return "table"
    if intent in ("explain", "context_walk"):
        return "explain"
    if ambiguous or intent == "clarify":
        return "clarify"
    if intent == "report" or blueprint_id:
        return "report"
    if intent == "why":
        return "chart"
    if grouped and row_count > 12:
        return "table"
    if grouped and row_count > 1:
        return "chart"
    if row_count <= 1:
        return "kpi"
    if row_count > 12:
        return "table"
    return "chart"


def merge_evidence(parts: dict) -> dict:
    """Semantic definitions win, then KG links, then ontology category, then context scope."""
    conflicts = []
    semantic = (parts.get("semantic") or {})
    ontology = (parts.get("ontology") or {})
    if semantic.get("definition") and ontology.get("description") and semantic.get("definition") == "conflict":
        conflicts.append({"field": "definition", "winner": "semantic"})
    return {
        "semantic": semantic,
        "knowledge_graph": parts.get("knowledge_graph") or {},
        "ontology": ontology,
        "context": parts.get("context") or {},
        "conflicts": conflicts,
    }


def _nums(text: str) -> list[float]:
    out = []
    for whole, frac in _NUMBER.findall(text or ""):
        try:
            out.append(float(whole.replace(",", "") + (("." + frac) if frac else "")))
        except ValueError:
            continue
    return out


def _allowed(rows: list[dict]) -> list[float]:
    allowed = []
    for row in rows or []:
        for value in row.values():
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                allowed.append(float(value))
            else:
                allowed.extend(_nums(str(value)))
    return allowed


def numbers_bound(text: str, rows: list[dict]) -> tuple[bool, list[float]]:
    allowed = _allowed(rows)
    bad = []
    for number in _nums(text):
        if not any(abs(number - candidate) <= max(0.05, 0.005 * max(1.0, abs(number))) for candidate in allowed):
            bad.append(number)
    return (not bad), bad
