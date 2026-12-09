"""Phase 6 — server-side ECharts specs from measured rows. Values come straight
from the rows; a chart is produced only when one fits."""

from __future__ import annotations

from backend.app.supervisor.charts import echarts_spec


def test_a_few_parts_of_a_whole_become_a_donut():
    spec = echarts_spec(["dim", "value"],
                        [["Active", 80], ["Retired", 12], ["Draft", 5]], kind="chart")
    assert spec["kind"] == "donut"
    data = spec["option"]["series"][0]["data"]
    assert [d["name"] for d in data] == ["Active", "Retired", "Draft"]
    assert [d["value"] for d in data] == [80, 12, 5]


def test_a_chart_type_named_in_the_question_wins():
    rows = [["Active", 80], ["Retired", 12], ["Draft", 5]]
    spec = echarts_spec(["dim", "value"], rows, kind="chart", question="show it as a bar chart")
    assert spec["kind"] == "bar"
    assert spec["option"]["xAxis"]["data"] == ["Active", "Retired", "Draft"]
    assert echarts_spec(["dim", "value"], rows, question="as a pie")["kind"] == "pie"


def test_the_data_shape_picks_the_chart():
    months = [[f"2024-{m:02d}", m * 10] for m in range(1, 9)]
    assert echarts_spec(["dim", "value"], months)["kind"] == "line"
    many = [[f"c{i}", i + 1] for i in range(40)]
    assert echarts_spec(["dim", "value"], many)["kind"] == "treemap"
    long_labels = [[f"A very long category label {i}", i + 1] for i in range(8)]
    assert echarts_spec(["dim", "value"], long_labels)["kind"] == "hbar"


def test_only_picture_words_ask_for_a_chart():
    from backend.app.supervisor.charts import wants_chart
    assert wants_chart("show batches by disposition as a chart")
    assert wants_chart("Plot quality checks by type") and wants_chart("visualize formulas")
    assert not wants_chart("How many production batches are there by disposition?")
    assert not wants_chart("barcode count")           # a word that merely contains "bar"


def test_single_value_becomes_a_kpi():
    spec = echarts_spec(["value"], [[119965]], kind="kpi", title="Formula")
    assert spec == {"kind": "kpi", "value": 119965, "label": "Formula"}


def test_time_like_categories_become_a_line():
    spec = echarts_spec(["dim", "value"],
                        [["2024-01", 10], ["2024-02", 14], ["2024-03", 9]], kind="chart")
    assert spec["kind"] == "line"
    assert spec["option"]["series"][0]["type"] == "line"


def test_no_numeric_column_returns_none():
    assert echarts_spec(["a", "b"], [["x", "y"], ["p", "q"]], kind="chart") is None


def test_empty_returns_none():
    assert echarts_spec([], [], kind="chart") is None
    assert echarts_spec(["value"], [], kind="kpi") is None


def test_single_row_with_category_is_a_bar_not_kpi():
    spec = echarts_spec(["dim", "value"], [["Active", 80]], kind="chart")
    assert spec["kind"] == "bar" and spec["option"]["series"][0]["data"] == [80]


def test_data_words_are_not_chart_requests():
    from backend.app.supervisor.charts import requested_type, wants_chart
    assert not wants_chart("products by therapeutic area")
    assert not wants_chart("how many sales order lines by status")
    assert requested_type("sales order lines by status as a chart") is None
    assert requested_type("show it as a line chart") == "line"
    assert requested_type("revenue trend chart") == "line"
