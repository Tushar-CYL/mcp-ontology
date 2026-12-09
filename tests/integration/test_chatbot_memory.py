"""The chatbot's memory on DuckDB: sessions, turns, preferences, facts, audit."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db import duck
from chatbot.memory import ChatMemory


@pytest.fixture()
def mem(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_DB_PATH", str(tmp_path / "strata.duckdb"))
    duck.reset()
    yield ChatMemory(user_key="ana")
    duck.reset()


def test_a_session_is_made_once_and_reused(mem):
    sid = mem.ensure_session("shop")
    assert uuid.UUID(sid)
    assert mem.ensure_session("shop", sid) == sid                    # the same id comes back
    assert mem.ensure_session("shop", str(uuid.uuid4())) != sid      # an unknown id starts a new one
    assert mem.ensure_session("shop", "not-a-uuid") not in ("", None)  # junk never crashes


def test_turns_come_back_oldest_first_with_their_meta(mem):
    sid = mem.ensure_session("shop")
    mem.add("shop", "user", "how many customers?", session_id=sid)
    mem.add("shop", "assistant", "There are 40.", meta={"rows": 40, "tables": ["customer"]}, session_id=sid)
    turns = mem.recent("shop", session_id=sid)
    assert [t["role"] for t in turns] == ["user", "assistant"]
    assert turns[1]["meta"] == {"rows": 40, "tables": ["customer"]}
    assert isinstance(turns[0]["ts"], float)
    assert mem.as_messages("shop", session_id=sid)[0] == {"role": "user", "content": "how many customers?"}


def test_recent_without_a_session_is_this_users_history_for_that_ontology(mem):
    mem.add("shop", "user", "mine")
    other = ChatMemory(user_key="bob")
    other.add("shop", "user", "bobs")
    mem.add("other-onto", "user", "elsewhere")
    assert [t["content"] for t in mem.recent("shop")] == ["mine"]


def test_the_first_question_names_the_session(mem):
    sid = mem.ensure_session("shop")
    mem.add("shop", "user", "What is revenue by segment this quarter?", session_id=sid)
    mem.add("shop", "user", "and last quarter?", session_id=sid)
    with duck.connect() as con:
        title = con.execute("SELECT title FROM chat_sessions WHERE id = %s::uuid", [sid]).fetchone()["title"]
    assert title == "What is revenue by segment this quarter?"


def test_long_term_facts_are_recalled_by_a_word_and_by_recency(mem):
    mem.remember("shop", "Fiscal year starts in April", kind="fact", meta={"src": "ana"})
    mem.remember("shop", "Revenue means billed orders", kind="definition")
    hits = mem.recall("shop", "revenue")
    assert [h["content"] for h in hits] == ["Revenue means billed orders"]
    assert len(mem.recall("shop")) == 2
    assert mem.recall("shop", "nothing like this") == []
    assert mem.recall("other", "revenue") == []


def test_preferences_merge_rather_than_replace(mem):
    assert mem.get_prefs() == {}
    mem.set_prefs({"currency": "EUR"})
    mem.set_prefs({"chart": "bar"})
    assert mem.get_prefs() == {"currency": "EUR", "chart": "bar"}
    mem.set_prefs({"currency": "USD"})
    assert mem.get_prefs() == {"currency": "USD", "chart": "bar"}


def test_audit_keeps_what_happened(mem):
    mem.audit("answered", "shop", {"rows": 3})
    with duck.connect() as con:
        row = con.execute("SELECT event, detail, user_key FROM chat_audit").fetchone()
    assert row == {"event": "answered", "detail": {"rows": 3}, "user_key": "ana"}


def test_no_postgres_is_needed_to_answer(tmp_path, monkeypatch):
    """The whole chatbot path must not import a Postgres driver."""
    import subprocess
    import sys
    code = ("import sys, chatbot, chatbot.memory, chatbot.agent;"
            "print('psycopg' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env={**__import__("os").environ, "STRATA_DB_PATH": str(tmp_path / "x.duckdb")})
    assert out.stdout.strip().endswith("False"), out.stdout + out.stderr
