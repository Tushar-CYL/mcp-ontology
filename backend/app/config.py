"""Settings for the reporting database. Chat v2 stays off."""

from __future__ import annotations

import os


def database_url() -> str:
    return (
        os.environ.get("REPORTING_DATABASE_URL")
        or "postgresql://postgres:postgres@127.0.0.1:5434/strata_reporting"
    ).strip()


def reporting_role_url() -> str:
    return (
        os.environ.get("REPORTING_RO_URL")
        or "postgresql://reporting_ro:reporting_ro@127.0.0.1:5434/strata_reporting"
    ).strip()


# Old POST /api/chat/{oid} stays. These turn on the v2 stream, export, and patches.
CHAT_V2_ENABLED = True
REPORT_EXPORT_XLSX = True
REPORT_PATCH = True


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# Cross-session conversation memory: recall a user's recent turns into a chat
# turn and record the new exchange. Best-effort; off disables both.
CHAT_MEMORY = _flag("STRATA_CHAT_MEMORY", True)

# LLM business narrative over the gathered evidence. With no live model (mock)
# it is a no-op and the deterministic template answer is kept.
CHAT_LLM = _flag("STRATA_CHAT_LLM", True)

# RAG: retrieve the business terms most relevant to a question (pgvector) and
# ground the answer in them. Off when the embedding model is unavailable.
CHAT_RAG = _flag("STRATA_CHAT_RAG", True)

# Read the ontology + knowledge graph from Postgres (ontology.* + AGE) instead
# of the DuckDB layer. Falls back to DuckDB automatically when Postgres has no
# ontology loaded.
ONTOLOGY_PG = _flag("STRATA_ONTOLOGY_PG", True)
