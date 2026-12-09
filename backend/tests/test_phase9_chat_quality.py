"""Phase 9 — the chat actually answers: metrics are executable (sum/avg, not
just counts), resolve by title, follow-ups carry the subject ('chart this'),
values are correct, and charts/kpis get an ECharts spec."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db.engine import connect
from backend.app.mcp import context as ctx
from backend.app.mcp import semantic_tools as st
from backend.app.sql.compiler import compile_sql
from backend.app.sql.executor import run_sql
from backend.app.supervisor.run import iter_events

ENT = {"tenant": "default", "role": "manager"}


@pytest.fixture
def user():
    uid = f"test_{uuid.uuid4().hex[:12]}"
    yield uid
    with connect() as con:
        con.execute("DELETE FROM app.conversation WHERE user_id = %s", [uid])
        con.execute("DELETE FROM app.app_user WHERE id = %s", [uid])
        con.commit()


def _answer(evs):
    return "".join(e.get("text", "") for e in evs if e["type"] == "text.delta")


def _artifacts(evs):
    return [e for e in evs if e["type"] == "artifact.ready"]


def test_sum_metric_is_executable():
    c = compile_sql("total_target_value", entitlements=ENT)
    assert c["ok"]
    r = run_sql(c["data"]["sql"])
    assert r["ok"] and float(r["rows"][0]["value"]) > 0


def test_find_metric_resolves_by_title():
    tok = ctx.bind(None, "cpg")
    try:
        out = st.find_metric("what is the total target value")
    finally:
        ctx.reset(tok)
    assert out["data"]["metric"]["name"] == "total_target_value"


def test_value_question_returns_the_number_with_a_chart(user):
    evs = list(iter_events(None, "cpg", "what is the total target value", user_id=user))
    arts = _artifacts(evs)
    assert arts and arts[0]["kind"] in ("kpi", "chart")
    assert "echarts" in arts[0]["payload"]
    assert "10,086,245" in _answer(evs)


def test_metric_name_beats_a_keyword_collision(user):
    # "rejected production batches" must not become product_count
    evs = list(iter_events(None, "cpg", "how many rejected production batches", user_id=user))
    assert "58,205" in _answer(evs)
    assert "Rejected Production Batches" in _answer(evs)


def test_follow_up_chart_carries_the_subject(user):
    list(iter_events(None, "cpg", "Should we certify Total Target Value?", user_id=user))
    evs = list(iter_events(None, "cpg", "can you make a chart for this", user_id=user))
    arts = _artifacts(evs)
    # the follow-up resolves "this" to Total Target Value and charts it (a breakdown)
    assert arts and "echarts" in arts[0]["payload"]
    pres = next(e for e in evs if e["type"] == "presentation")
    assert pres["headline"] == "Total Target Value"
    assert arts[0]["payload"]["echarts"]["kind"] in ("bar", "hbar", "line", "donut", "pie", "treemap", "kpi")


def test_by_dimension_produces_a_grouped_chart(user):
    evs = list(iter_events(None, "cpg", "formula count by status", user_id=user))
    arts = _artifacts(evs)
    assert arts
    payload = arts[0]["payload"]
    # grouped: more than one row, headed with the real field, not "dim"
    assert len(payload["rows"]) > 1 and payload["columns"][0] == "Status"
    assert arts[0]["kind"] == "table"                 # no picture word: a table


def test_a_field_the_question_names_is_a_breakdown_in_any_dataset(user):
    """Pharma: "how many are serious" splits by the table's own `serious`
    column (not only a fixed CPG list), in the selected dataset."""
    from backend.app.db.engine import connect
    with connect() as con:
        has = con.execute("SELECT count(*) AS n FROM semantic.metric_definition "
                          "WHERE ontology_id = 'pharma' AND name = 'pharma_adverse_event_count'"
                          ).fetchone()["n"]
    if not has:
        pytest.skip("no pharma dataset built on this machine")
    evs = list(iter_events(None, "pharma",
                           "How many adverse events are there, and how many are serious?",
                           user_id=user))
    arts = _artifacts(evs)
    # no picture word: a structured table, split by `serious`
    assert arts and arts[0]["kind"] == "table"
    dims = {str(r[0]) for r in arts[0]["payload"]["rows"]}
    assert dims and len(dims) <= 3                  # Y / N (and maybe blank)
    assert "Adverse Event" in _answer(evs)
    # asked for a chart: the same split, drawn
    evs = list(iter_events(None, "pharma", "Show adverse events by serious as a chart",
                           user_id=user))
    arts = _artifacts(evs)
    assert arts[0]["kind"] == "chart" and arts[0]["payload"]["echarts"]["kind"] == "donut"


def test_the_measured_column_is_not_its_own_breakdown(user):
    evs = list(iter_events(None, "cpg", "what is the total target value", user_id=user))
    assert "10,086,245" in _answer(evs)
