"""Phase 1 exit: semantic views match the published CPG record counts."""

from __future__ import annotations

import os

import psycopg
import pytest

RO_URL = os.environ.get(
    "REPORTING_RO_URL",
    "postgresql://reporting_ro:reporting_ro@127.0.0.1:5434/strata_reporting",
)

# Counts from the live ontology (GET /api/onto/cpg) at the time of the load.
EXPECTED = {
    "semantic.v_brand": 80,
    "semantic.v_formula_ingredient": 1_379_789,
    "semantic.v_ingredient": 18_000,
    "semantic.v_plant": 60,
    "semantic.v_packaging_component": 159_680,
    "semantic.v_product": 80_000,
    "semantic.v_category": 40,
    "semantic.v_claim": 59_793,
    "semantic.v_formula": 119_965,
    "semantic.v_specification": 199_966,
    "semantic.v_batch": 231_592,
    "semantic.v_production_order": 115_738,
    "semantic.v_quality_check": 463_592,
    "semantic.v_raw_material": 25_000,
    "semantic.v_supplier": 6_000,
    "semantic.v_trial": 156_234,
    "semantic.v_trial_result": 467_739,
}


@pytest.fixture(scope="module")
def ro():
    try:
        con = psycopg.connect(RO_URL)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"reporting database is not up: {exc}")
    yield con
    con.close()


@pytest.mark.parametrize("view,expected", list(EXPECTED.items()))
def test_view_count_matches_ontology(ro, view, expected):
    got = ro.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
    assert got == expected


def test_formula_ingredient_connects_to_formula(ro):
    linked = ro.execute(
        "SELECT count(*) FROM semantic.v_formula_ingredient_link"
    ).fetchone()[0]
    ingredients = ro.execute(
        "SELECT count(*) FROM semantic.v_formula_ingredient"
    ).fetchone()[0]
    assert linked == ingredients
    assert linked == EXPECTED["semantic.v_formula_ingredient"]


def test_reporting_role_cannot_read_base_tables(ro):
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ro.execute("SELECT count(*) FROM analytics.formula")
    finally:
        ro.rollback()
