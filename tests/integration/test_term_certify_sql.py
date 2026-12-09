"""Term certify + SQL attributes under terms + process edges."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from ontology import simple, term_attrs as ta


def _db(path):
    con = sqlite3.connect(path)
    con.executescript("""
        create table formula(formula_id integer primary key, formula_code text);
        create table batch(batch_id integer primary key, batch_code text, formula_id integer);
    """)
    con.executemany("insert into formula values(?,?)", [(1, "F1"), (2, "F2")])
    con.executemany("insert into batch values(?,?,?)", [(1, "B1", 1), (2, "B2", 2)])
    con.commit(); con.close()
    return path


@pytest.fixture
def layer(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_db(tmp_path / "cpg.db")), source="cpg")
    return layer


def test_certify_sql_and_process_edges(layer, tmp_path):
    hist = tmp_path / "q.sql"
    hist.write_text(
        "SELECT b.batch_code FROM batch b JOIN formula f ON b.formula_id = f.formula_id;\n"
        "SELECT COUNT(formula_id) FROM formula;\n",
        encoding="utf-8")
    out = simple.create_and_build(
        layer, "CPG cert", ["cpg"], repository="cpg",
        query_history_paths=[str(hist)],
    )
    oid = out["ontology"]
    view = simple.view(layer.graph, oid)
    formula = next(t for t in view["things"] if t["name"] == "Formula")
    ta.certify_thing(layer, oid, formula["key"], by="asha", note="ready")
    view = simple.view(layer.graph, oid)
    formula = next(t for t in view["things"] if t["name"] == "Formula")
    assert formula["certified"] is True

    # Process edges typed
    assert view.get("process_links"), view.get("summary")
    assert any(e.get("predicate") in ("produces", "uses") for e in view["process_links"])

    # SQL attribute under term
    expr = "SELECT COUNT(*) AS n FROM formula"
    saved = ta.upsert_sql_attr(layer, oid, concept=formula["key"], name="Formula count",
                               expression=expr, description="how many formulas", by="asha")
    assert saved["status"] == "draft"
    ta.certify_sql_attr(layer, oid, saved["key"], by="asha")
    view = simple.view(layer.graph, oid)
    calcs = [c for c in view["calculations"] if c.get("source") == "term"]
    assert any(c["name"] == "Formula count" and c["status"] == "certified" for c in calcs)
