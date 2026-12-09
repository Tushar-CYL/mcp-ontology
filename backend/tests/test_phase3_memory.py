"""Phase 3 — conversation memory: a user's turns are recorded and recalled
across sessions, kept per user + ontology, and isolated between users."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db.engine import connect
from backend.app.mcp.context_tools import get_session_memory
from backend.app.memory import store as memory

ONTO = "cpg"


@pytest.fixture
def user():
    uid = f"test_{uuid.uuid4().hex[:12]}"
    yield uid
    # clean up: conversations cascade to turns, then remove the user
    try:
        with connect() as con:
            con.execute("DELETE FROM app.conversation WHERE user_id = %s", [uid])
            con.execute("DELETE FROM app.app_user WHERE id = %s", [uid])
            con.commit()
    except Exception:
        pass


def test_record_then_recall_round_trip(user):
    memory.record(user, ONTO, role="manager", question="How many formulas?",
                  answer="There are 119,965 formulas.")
    turns = memory.recall(user, ONTO, k=5)
    assert len(turns) == 2
    assert turns[0] == {"role": "user", "content": "How many formulas?"}
    assert turns[1]["role"] == "assistant" and "119,965" in turns[1]["content"]


def test_memory_is_oldest_first_and_spans_sessions(user):
    # two separate calls simulate two sessions; they reuse the user's conversation
    memory.record(user, ONTO, role="manager", question="Q1", answer="A1")
    memory.record(user, ONTO, role="manager", question="Q2", answer="A2")
    turns = memory.recall(user, ONTO, k=5)
    contents = [t["content"] for t in turns]
    assert contents == ["Q1", "A1", "Q2", "A2"]          # oldest first, across sessions


def test_users_are_isolated(user):
    other = f"test_{uuid.uuid4().hex[:12]}"
    try:
        memory.record(user, ONTO, role="manager", question="mine", answer="mine-a")
        memory.record(other, ONTO, role="manager", question="theirs", answer="theirs-a")
        mine = [t["content"] for t in memory.recall(user, ONTO)]
        assert "mine" in mine and "theirs" not in mine
    finally:
        with connect() as con:
            con.execute("DELETE FROM app.conversation WHERE user_id = %s", [other])
            con.execute("DELETE FROM app.app_user WHERE id = %s", [other])
            con.commit()


def test_recall_respects_k(user):
    for i in range(8):
        memory.record(user, ONTO, role="manager", question=f"Q{i}", answer=f"A{i}")
    turns = memory.recall(user, ONTO, k=2)
    assert len(turns) == 4                                # k exchanges = 2*2 turns
    assert turns[-1]["content"] == "A7"                   # the most recent is kept


def test_get_session_memory_tool_returns_prior_turns(user):
    memory.record(user, ONTO, role="manager", question="hello", answer="hi there")
    out = get_session_memory(f"{user}|{ONTO}", k=5)
    assert out["ok"] is True
    contents = [t["content"] for t in out["data"]["prior_turns"]]
    assert contents == ["hello", "hi there"]


def test_recall_empty_for_unknown_user():
    assert memory.recall(f"nobody_{uuid.uuid4().hex}", ONTO) == []
