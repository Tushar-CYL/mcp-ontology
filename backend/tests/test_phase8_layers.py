"""Phase 8 — the 3-layer chat (Ontology + Semantic + Context). Same engine as
Chat with Data, but it never builds a report; the data chat still does."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db.engine import connect
from backend.app.supervisor.run import iter_events


@pytest.fixture
def user():
    uid = f"test_{uuid.uuid4().hex[:12]}"
    yield uid
    try:
        with connect() as con:
            con.execute("DELETE FROM app.conversation WHERE user_id = %s", [uid])
            con.execute("DELETE FROM app.app_user WHERE id = %s", [uid])
            con.commit()
    except Exception:
        pass


def _events(question, user, **kw):
    return list(iter_events(None, "cpg", question, user_id=user, **kw))


def test_layers_chat_never_builds_a_report(user):
    types = [e["type"] for e in _events("give me the weekly formula report", user, layers_only=True)]
    assert "report.version" not in types
    assert "text.done" in types                      # it still answers


def test_data_chat_suggests_the_report_builder_not_a_blueprint(user):
    # blueprint auto-reports are retired: a chat question suggests the builder
    types = [e["type"] for e in _events("give me the weekly formula report", user, layers_only=False)]
    assert "report.version" not in types
    assert "report.suggestion" in types


def test_layers_chat_marks_its_mode(user):
    evs = _events("how many formulas are there", user, layers_only=True)
    trace = next(e for e in evs if e["type"] == "trace")
    assert trace["mode"] == "layers"
    assert any(e["type"] == "text.done" for e in evs)
