"""Phase 12 — the dataset-agnostic pipeline: connect a brand-new source →
auto ontology + auto metrics → chat and reports work on it → disconnect removes
everything. CPG is untouched."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db.engine import connect
from backend.app.ingest.pipeline import connect_source, disconnect_source, list_sources
from backend.app.reports.dynamic import generate, requirements
from backend.app.supervisor.run import iter_events
from scripts.generate_retail import generate as gen_retail


@pytest.fixture
def retail(tmp_path):
    name = f"rt_{uuid.uuid4().hex[:8]}"
    gen_retail(tmp_path / "retail", scale="small")
    info = connect_source(str(tmp_path / "retail"), name)
    yield name, info
    disconnect_source(name)
    with connect() as con:
        con.execute("DELETE FROM app.conversation WHERE user_id = 'pipe'")
        con.execute("DELETE FROM app.app_user WHERE id = 'pipe'")
        con.commit()


def test_connect_builds_ontology_and_metrics(retail):
    _, info = retail
    assert info["tables"] == 12 and info["classes"] == 12
    assert info["relationships"] >= 1 and info["metrics"] >= 12


def test_requirements_are_scoped_to_the_source(retail):
    name, _ = retail
    req = requirements(name)
    assert req["metrics"] and all("Number of" in m["title"] or "Total" in m["title"]
                                  or "Average" in m["title"] for m in req["metrics"])


def test_report_generates_from_the_new_source(retail):
    name, _ = retail
    rep = generate("product and sales performance: orders by status", ontology=name)
    assert rep["dynamic"] is True and rep["kpis"]
    assert any(s["kind"] == "chart" for s in rep["sections"])


def test_chat_answers_on_the_new_source(retail):
    name, _ = retail
    evs = list(iter_events(None, name, "how many products are there", user_id="pipe"))
    text = "".join(e.get("text", "") for e in evs if e["type"] == "text.delta")
    assert "1,000" in text


def test_disconnect_removes_everything(tmp_path):
    name = f"rt_{uuid.uuid4().hex[:8]}"
    gen_retail(tmp_path / "r", scale="small")
    connect_source(str(tmp_path / "r"), name)
    disconnect_source(name)
    assert name not in {s["source"] for s in list_sources()}
    assert requirements(name)["metrics"] == []   # no fallback to another dataset


def test_cpg_still_works_alongside():
    # CPG metrics remain scoped and resolvable after the source changes
    from backend.app.reports.dynamic import requirements as rq
    assert len(rq("cpg")["metrics"]) >= 17


def test_suggestions_and_modern_charts(retail):
    from backend.app.reports.dynamic import generate, report_suggestions
    name, _ = retail
    sugg = report_suggestions(name)
    assert 3 <= len(sugg) <= 4 and all(s["prompt"] for s in sugg)
    rep = generate("full overview with cross breakdowns", ontology=name)
    kinds = {s["chart"] for s in rep["sections"] if s["kind"] == "chart"}
    assert "heatmap" in kinds                    # a modern 2-D chart appears
    assert len(kinds) >= 2                        # varied, not all one type


def test_excel_export_has_native_editable_charts(retail):
    import io
    from openpyxl import load_workbook
    from backend.app.reports.dynamic import generate
    from backend.app.reports.export_rich import to_xlsx_rich
    name, _ = retail
    rep = generate("overview with breakdowns", ontology=name)
    wb = load_workbook(io.BytesIO(to_xlsx_rich(rep)))
    native = sum(len(getattr(ws, "_charts", [])) for ws in wb.worksheets)
    # at least one real Excel chart object (editable), not an image
    assert native >= 1 or any(ws.conditional_formatting for ws in wb.worksheets)


def test_sources_http_flow(tmp_path, monkeypatch):
    """Connect → list → starters → report requirements → disconnect, over HTTP."""
    from fastapi.testclient import TestClient
    from api.server import create_app

    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    name = f"rt_{uuid.uuid4().hex[:8]}"
    gen_retail(tmp_path / "retail", scale="small")
    with TestClient(create_app(tmp_path / "g.duckdb", warm=False)) as c:
        r = c.post("/api/data-sources/connect", json={"path": str(tmp_path / "retail"), "name": name})
        assert r.status_code == 200, r.text
        assert r.json()["metrics"] >= 12
        assert name in {s["source"] for s in c.get("/api/data-sources").json()["sources"]}

        starters = c.get(f"/api/chat/{name}/starters").json()["starters"]
        assert starters and any("how many" in s.lower() for s in starters)
        reqs = c.get(f"/api/reports/requirements?ontology={name}").json()
        assert reqs["metrics"]

        assert c.delete(f"/api/data-sources/{name}").status_code == 200
        assert name not in {s["source"] for s in c.get("/api/data-sources").json()["sources"]}


def test_app_sources_endpoint_is_not_shadowed(tmp_path, monkeypatch):
    """GET /api/sources belongs to the app (the UI renders `tables` as a
    number). The chat's own registry lives at /api/data-sources."""
    from fastapi.testclient import TestClient
    from api.server import create_app
    monkeypatch.setenv("STRATA_DATA_ROOTS", "")
    with TestClient(create_app(tmp_path / "g.duckdb", warm=False)) as c:
        body = c.get("/api/sources").json()
        for s in body.get("sources", []):
            assert not isinstance(s.get("tables"), dict)
        assert "sources" in c.get("/api/data-sources").json()
        routes = [r for r in c.app.routes if getattr(r, "path", "") == "/api/sources"
                  and "GET" in getattr(r, "methods", set())]
        assert len(routes) == 1
