"""Phase 1 exit: semantic views match the published CPG record counts."""

from __future__ import annotations

import pytest

from backend.app.db import duck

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
    """A reader on the seeded CPG tables (see conftest: loaded from data/raw/cpg)."""
    with duck.connect(readonly=True, dict_rows=False) as con:
        yield con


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


def test_answers_can_only_read_the_curated_views():
    """What the old read-only database role enforced is the validator's job now."""
    from backend.app.sql.executor import run_sql
    assert run_sql("SELECT count(*) AS n FROM semantic.v_formula")["ok"]
    for bad in ("SELECT count(*) AS n FROM analytics.formula",
                "DELETE FROM analytics.formula", "DROP TABLE analytics.formula"):
        assert not run_sql(bad)["ok"], bad
