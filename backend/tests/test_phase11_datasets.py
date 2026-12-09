"""Phase 11 — retail & pharma generators and the generic Postgres load/unload:
connect a source → it loads into its own schema (readable by the RO role);
remove it → the schema and registry row are deleted."""

from __future__ import annotations

import uuid

import pytest

from backend.app.db.engine import connect
from backend.app.ingest.source_loader import (
    drop_source, list_sources, load_source, schema_name, source_tables,
)
from scripts.generate_pharma import generate as gen_pharma
from scripts.generate_retail import generate as gen_retail


def test_retail_generator_makes_the_tables(tmp_path):
    counts = gen_retail(tmp_path / "retail", scale="small")
    assert {"product", "sales_order", "order_item", "customer", "store"} <= set(counts)
    assert counts["order_item"] > counts["sales_order"] > 0


def test_pharma_generator_makes_the_tables(tmp_path):
    counts = gen_pharma(tmp_path / "pharma", scale="small")
    assert {"drug", "prescription", "clinical_trial", "patient", "adverse_event"} <= set(counts)
    assert counts["prescription"] > 0 and counts["drug"] > 0


@pytest.fixture
def source(tmp_path):
    name = f"test_{uuid.uuid4().hex[:10]}"
    gen_retail(tmp_path / "data", scale="small")
    yield name, tmp_path / "data"
    drop_source(name)


def test_load_creates_schema_and_rows(source):
    name, folder = source
    out = load_source(folder, name)
    assert out["schema"] == schema_name(name)
    assert out["tables"]["product"] == 1_000 and out["rows"] > 50_000
    cols = source_tables(name)
    assert "product_id" in cols["product"]
    assert name in {s["source"] for s in list_sources()}


def test_loaded_source_is_readable_by_the_ro_role(source):
    name, folder = source
    load_source(folder, name)
    with connect(readonly=True) as con:
        n = con.execute(f'SELECT count(*) AS n FROM "{schema_name(name)}"."product"').fetchone()["n"]
    assert n == 1_000


def test_drop_removes_schema_and_registry(tmp_path):
    name = f"test_{uuid.uuid4().hex[:10]}"
    gen_retail(tmp_path / "d", scale="small")
    load_source(tmp_path / "d", name)
    drop_source(name)
    assert name not in {s["source"] for s in list_sources()}
    with connect() as con:
        exists = con.execute(
            "SELECT count(*) AS n FROM information_schema.schemata WHERE schema_name = %s",
            [schema_name(name)]).fetchone()["n"]
    assert exists == 0
