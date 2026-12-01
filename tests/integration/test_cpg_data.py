"""The CPG data generator writes a connected, mostly-clean dataset with a small,
known share of deliberate data-quality problems. We test at the 'small' scale:
it must be deterministic, referentially sound where it should be, and carry the
flaws the review/proof features rely on."""

from __future__ import annotations

import csv

import pytest

from scripts.generate_cpg import SCALES, generate

TABLES = {
    "brand", "category", "supplier", "raw_material", "ingredient", "product",
    "formula", "formula_ingredient", "specification", "trial", "trial_result",
    "packaging_component", "plant", "production_order", "batch", "quality_check",
    "claim",
}


def _read(folder, name):
    with (folder / f"{name}.csv").open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def cpg(tmp_path_factory):
    out = tmp_path_factory.mktemp("cpg")
    counts = generate(out, "small", seed=7)
    rows = {name: _read(out, name) for name in TABLES}
    return out, counts, rows


def test_every_table_is_written_with_the_counts_returned(cpg):
    out, counts, rows = cpg
    assert set(counts) == TABLES
    for name in TABLES:
        assert (out / f"{name}.csv").exists()
        assert counts[name] == len(rows[name]) > 0


def test_core_counts_match_the_small_scale(cpg):
    _out, _counts, rows = cpg
    s = SCALES["small"]
    assert len(rows["brand"]) == s.brands
    assert len(rows["supplier"]) == s.suppliers
    assert len(rows["ingredient"]) == s.ingredients
    assert len(rows["product"]) == s.products
    assert len(rows["plant"]) == s.plants


def test_generation_is_deterministic(tmp_path):
    a = generate(tmp_path / "a", "small", seed=7)
    b = generate(tmp_path / "b", "small", seed=7)
    assert a == b
    # same seed, same bytes
    assert (tmp_path / "a" / "product.csv").read_bytes() == (tmp_path / "b" / "product.csv").read_bytes()


def test_foreign_keys_resolve_except_the_seeded_orphans(cpg):
    _out, _counts, rows = cpg
    products = {r["product_id"] for r in rows["product"]}
    brands = {r["brand_id"] for r in rows["brand"]}
    suppliers = {r["supplier_id"] for r in rows["supplier"]}
    materials = {r["material_id"] for r in rows["raw_material"]}
    ingredients = {r["ingredient_id"] for r in rows["ingredient"]}
    formulas = {r["formula_id"] for r in rows["formula"]}

    assert all(r["brand_id"] in brands for r in rows["product"])
    assert all(r["category_id"] for r in rows["product"])
    assert all(r["supplier_id"] in suppliers for r in rows["raw_material"])
    assert all(r["material_id"] in materials for r in rows["ingredient"])
    assert all(r["product_id"] in products for r in rows["formula"])
    assert all(r["formula_id"] in formulas for r in rows["formula_ingredient"])
    # trials, batches and quality checks chain back cleanly
    trials = {r["trial_id"] for r in rows["trial"]}
    assert all(r["formula_id"] in formulas for r in rows["trial"])
    assert all(r["trial_id"] in trials for r in rows["trial_result"])
    pos = {r["production_order_id"] for r in rows["production_order"]}
    batches = {r["batch_id"] for r in rows["batch"]}
    assert all(r["production_order_id"] in pos for r in rows["batch"])
    assert all(r["batch_id"] in batches for r in rows["quality_check"])


def test_the_seeded_data_quality_problems_are_present(cpg):
    _out, _counts, rows = cpg
    ingredients = {r["ingredient_id"] for r in rows["ingredient"]}
    fi = rows["formula_ingredient"]
    # orphan ingredient links exist, but stay a small minority
    orphans = [r for r in fi if r["ingredient_id"] not in ingredients]
    assert orphans, "expected some orphan ingredient links"
    assert len(orphans) < 0.05 * len(fi)
    # negative percentages exist
    assert any(float(r["percentage"]) < 0 for r in fi)
    # some products miss a GTIN or a launch status
    assert any(not r["gtin"] for r in rows["product"])
    assert any(not r["launch_status"] for r in rows["product"])


def test_flaws_stay_a_small_minority_so_the_data_is_still_usable(cpg):
    _out, _counts, rows = cpg
    missing_gtin = sum(1 for r in rows["product"] if not r["gtin"])
    assert missing_gtin < 0.05 * len(rows["product"])
