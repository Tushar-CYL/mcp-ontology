"""Phase 10 — dynamic report generation: built from a requirement and the real
dataset (no fixed blueprint), with KPIs, varied chart types, grounded insights
and a SQL appendix. Preview and downloads use the same executed numbers."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from backend.app.reports.dynamic import generate, plan, requirements


def test_requirements_expose_metrics_and_dimensions():
    req = requirements()
    assert len(req["metrics"]) >= 17
    assert any(d["column"] == "status" for d in req["dimensions"])
    assert "donut" in req["chart_types"] and "bar" in req["chart_types"]


def test_plan_picks_metrics_for_the_requirement():
    p = plan("a report on formulas, batches and quality checks")
    names = [m["name"] for m in p["metrics"]]
    assert any("formula" in n for n in names)
    assert p["charts"]  # at least one chartable metric+dim


def test_generated_report_is_dynamic_with_varied_charts_and_real_numbers():
    rep = generate("product, formula and quality performance report")
    assert rep["dynamic"] is True
    charts = [s for s in rep["sections"] if s["kind"] == "chart"]
    assert len(charts) >= 2
    # charts are not all the same type (the old report repeated one bar)
    assert len({c["chart"] for c in charts}) >= 2
    # every chart has an ECharts spec and real rows
    for c in charts:
        assert c["echarts"]["series"] and len(c["rows"]) >= 2
    # KPIs, insights and SQL are grounded
    assert rep["kpis"] and rep["insights"] and rep["sql_appendix"]
    assert all(isinstance(k["value"], (int, float)) for k in rep["kpis"])


def test_no_fixed_blueprint_layout():
    # two different requirements produce different metric sets
    a = {m["name"] for m in plan("quality checks and trials")["metrics"]}
    b = {m["name"] for m in plan("suppliers and raw materials")["metrics"]}
    assert a != b


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    with TestClient(create_app(tmp_path / "g.duckdb", warm=False)) as c:
        yield c


def test_report_endpoints(client):
    assert client.get("/api/reports/requirements").status_code == 200
    r = client.post("/api/reports/generate",
                    json={"requirement": "formula and batch performance report"})
    assert r.status_code == 200
    body = r.json()
    assert body["dynamic"] is True and body["sections"]
    got = client.get(f"/api/reports/{body['id']}")
    assert got.status_code == 200 and got.json()["title"] == body["title"]
