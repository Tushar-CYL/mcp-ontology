"""Smoke: CPG / Pharma / Retail process seeds remap onto matching Data things."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from ontology import simple


def _db(path, ddl: str, rows: dict[str, list[tuple]]):
    con = sqlite3.connect(path)
    con.executescript(ddl)
    for table, vals in rows.items():
        con.executemany(
            f"insert into {table} values ({','.join('?' for _ in vals[0])})", vals)
    con.commit(); con.close()
    return path


@pytest.mark.parametrize("industry,ddl,rows,expect_any", [
    ("cpg", """
        create table formula(formula_id integer primary key, formula_code text);
        create table batch(batch_id integer primary key, batch_code text);
        create table claim(claim_id integer primary key, claim_text text);
     """, {
        "formula": [(1, "F1"), (2, "F2")],
        "batch": [(1, "B1"), (2, "B2")],
        "claim": [(1, "moisturises"), (2, "gentle")],
     }, {"Formula", "Batch", "Claim"}),
    ("pharma", """
        create table protocol(protocol_id integer primary key, protocol_code text);
        create table batch(batch_id integer primary key, batch_code text);
        create table deviation(deviation_id integer primary key, title text);
     """, {
        "protocol": [(1, "P1")],
        "batch": [(1, "GMP1")],
        "deviation": [(1, "temp excursion")],
     }, {"Protocol", "Batch", "Deviation"}),
    ("retail", """
        create table assortment(assortment_id integer primary key, name text);
        create table purchase_order(po_id integer primary key, po_code text);
        create table promotion(promo_id integer primary key, name text);
     """, {
        "assortment": [(1, "spring")],
        "purchase_order": [(1, "PO1")],
        "promotion": [(1, "BOGO")],
     }, {"Assortment", "Purchase Order", "Promotion"}),
])
def test_domain_process_remap_smoke(tmp_path, industry, ddl, rows, expect_any):
    layer = MiddleLayer(str(tmp_path / f"{industry}.duckdb"))
    src = _db(tmp_path / f"{industry}.db", ddl, rows)
    layer.add_source(str(src), source=industry)
    out = simple.create_and_build(
        layer, f"{industry} smoke", [industry], repository=industry,
        customer_process=f"1. Custom {industry} gate: Our local override for {industry}.\n",
    )
    proc = out["summary"].get("process") or {}
    assert "error" not in proc, proc
    assert proc.get("linked", 0) >= 1, proc
    things = {t["name"]: t for t in simple.view(layer.graph, out["ontology"])["things"]}
    assert any(things.get(n, {}).get("process_activity") for n in expect_any), {
        n: things.get(n) for n in expect_any
    }
