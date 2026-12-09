"""Presentation policy, number binding, and SQL allowlist."""

from backend.app.sql.validator import validate_sql
from backend.app.supervisor.policies import numbers_bound, presentation_for


def test_single_value_is_a_kpi():
    assert presentation_for("metric_lookup", row_count=1) == "kpi"


def test_small_breakdown_is_a_chart():
    assert presentation_for("comparison", row_count=4, grouped=True) == "chart"


def test_large_breakdown_is_a_table():
    assert presentation_for("comparison", row_count=20, grouped=True) == "table"


def test_why_is_a_chart():
    assert presentation_for("why", row_count=3, grouped=True) == "chart"


def test_report_intent_is_a_report():
    assert presentation_for("report", blueprint_id="weekly_formula_review") == "report"


def test_ambiguous_asks_instead_of_guessing():
    assert presentation_for("clarify", ambiguous=True) == "clarify"


def test_out_of_scope_is_refused():
    assert presentation_for("out_of_scope") == "refuse"


def test_invented_number_is_rejected():
    ok, bad = numbers_bound("Total is 999999.", [{"value": 12}])
    assert not ok
    assert 999999 in bad


def test_measured_number_is_kept():
    ok, bad = numbers_bound("Total is 12.", [{"value": 12}])
    assert ok and not bad


def test_select_star_is_rejected():
    ok, reason = validate_sql("SELECT * FROM semantic.v_formula")
    assert not ok and "SELECT *" in reason


def test_base_table_is_rejected():
    ok, reason = validate_sql("SELECT count(*) AS n FROM analytics.formula")
    assert not ok and "allowlist" in reason


def test_insert_is_rejected():
    ok, _reason = validate_sql("INSERT INTO semantic.v_formula VALUES (1)")
    assert not ok


def test_count_on_a_view_is_allowed():
    ok, reason = validate_sql("SELECT count(*) AS value FROM semantic.v_formula")
    assert ok, reason
