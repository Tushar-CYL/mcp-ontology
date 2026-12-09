"""PostgreSQL connection helpers for the chatbot store.

Analytics / ontology data still live in DuckDB (`MIDDLE_LAYER_GRAPH`).
This module is the chatbot's central store: sessions, memory, preferences, audit.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

DEFAULT_URL = "postgresql://postgres:postgres@127.0.0.1:5432/strata_chat"


def database_url() -> str:
    return (os.environ.get("CHATBOT_DATABASE_URL")
            or os.environ.get("DATABASE_URL")
            or DEFAULT_URL).strip()


def _admin_url() -> str:
    url = database_url()
    if "/" in url.rsplit("@", 1)[-1]:
        base, _db = url.rsplit("/", 1)
        return f"{base}/postgres"
    return "postgresql://postgres:postgres@127.0.0.1:5432/postgres"


def ensure_database() -> str:
    url = database_url()
    dbname = url.rsplit("/", 1)[-1].split("?")[0] or "strata_chat"
    with psycopg.connect(_admin_url(), autocommit=True) as con:
        exists = con.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", [dbname]
        ).fetchone()
        if not exists:
            con.execute(f'CREATE DATABASE "{dbname}"')
    return url


@contextmanager
def connect(*, row_factory=dict_row) -> Iterator[psycopg.Connection]:
    ensure_database()
    with psycopg.connect(database_url(), row_factory=row_factory) as con:
        yield con


def init_schema() -> dict:
    """Create chatbot tables. Returns feature flags (e.g. pgvector)."""
    ensure_database()
    features = {"pgvector": False}
    with psycopg.connect(database_url(), autocommit=True) as con:
        con.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        try:
            con.execute("CREATE EXTENSION IF NOT EXISTS vector")
            features["pgvector"] = True
        except Exception:  # noqa: BLE001
            features["pgvector"] = False

        con.execute("""
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                ontology_id TEXT NOT NULL,
                user_key TEXT NOT NULL DEFAULT 'anonymous',
                title TEXT NOT NULL DEFAULT 'New chat',
                prefs JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS chat_turns (
                id BIGSERIAL PRIMARY KEY,
                session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
                ontology_id TEXT NOT NULL,
                user_key TEXT NOT NULL DEFAULT 'anonymous',
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS chat_turns_ontology_ts
            ON chat_turns (ontology_id, created_at DESC)
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS chat_turns_session_ts
            ON chat_turns (session_id, created_at DESC)
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS chat_preferences (
                user_key TEXT PRIMARY KEY,
                prefs JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS long_term_memory (
                id BIGSERIAL PRIMARY KEY,
                ontology_id TEXT NOT NULL,
                user_key TEXT NOT NULL DEFAULT 'anonymous',
                kind TEXT NOT NULL DEFAULT 'fact',
                content TEXT NOT NULL,
                meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        if features["pgvector"]:
            try:
                con.execute("""
                    ALTER TABLE long_term_memory
                    ADD COLUMN IF NOT EXISTS embedding vector(384)
                """)
            except Exception:  # noqa: BLE001
                features["pgvector"] = False
        con.execute("""
            CREATE TABLE IF NOT EXISTS chat_audit (
                id BIGSERIAL PRIMARY KEY,
                ontology_id TEXT,
                user_key TEXT,
                event TEXT NOT NULL,
                detail JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
    return features
