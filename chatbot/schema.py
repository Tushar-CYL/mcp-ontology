"""Structured chatbot response (Pydantic) — what the UI and API share."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Section(BaseModel):
    title: str
    summary: str = ""
    bullets: list[str] = Field(default_factory=list)


class LayerHit(BaseModel):
    layer: str
    what: str


class ChatAnswer(BaseModel):
    """Clean business answer — no catalogue disclaimer spam."""

    headline: str = "Answer"
    explanation: str = ""
    sections: list[Section] = Field(default_factory=list)
    things: list[str] = Field(default_factory=list)
    layers_used: list[LayerHit] = Field(default_factory=list)
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    detail: str = ""
    confidence: Literal["high", "medium", "low"] = "medium"
    answerable: bool = True
    answer_source: str = "layers"
    mode: Literal["explain", "query"] = "explain"
    note: str = ""
    offers: dict[str, bool] = Field(default_factory=dict)

    def to_api(self, *, ontology_id: str, question: str, version: Any = None) -> dict:
        has_table = bool(self.columns and self.rows)
        has_sql = bool((self.sql or "").strip())
        offers = {
            "table": bool(self.offers.get("table", has_table) and has_table),
            "sql": bool(self.offers.get("sql", has_sql) and has_sql),
            "chart": bool(self.offers.get("chart", has_table) and has_table),
        }
        return {
            "ontology": ontology_id,
            "version": version,
            "question": question,
            "coverage": 1.0 if self.answerable else 0.0,
            "things": self.things,
            "unknown_words": [],
            "sql": self.sql if has_sql else None,
            "rows": self.rows if has_table else [],
            "columns": self.columns if has_table else [],
            "row_count": len(self.rows) if has_table else 0,
            "truncated": False,
            "fields_used": [],
            "repaired": False,
            "answerable": self.answerable,
            "explanation": self.explanation or self._fallback_text(),
            "detail": self.detail,
            "confidence": self.confidence,
            "checks": [],
            "mode": self.mode,
            "note": self.note,
            "records": [],
            "metric": None,
            "facts": [],
            "sections": [s.model_dump() for s in self.sections],
            "layers_used": [l.model_dump() for l in self.layers_used],
            "thinking": [],  # never dump research steps into the chat UI
            "headline": self.headline,
            "offers": offers,
            "answer_status": "answered" if self.answerable else "not_enough",
            "answer_source": self.answer_source,
        }

    def _fallback_text(self) -> str:
        parts = [self.headline] if self.headline else []
        for s in self.sections:
            parts.append(f"{s.title}: {s.summary}".strip(": "))
            parts.extend(f"• {b}" for b in s.bullets[:8])
        return "\n".join(p for p in parts if p).strip() or "Not enough evidence to answer yet."
