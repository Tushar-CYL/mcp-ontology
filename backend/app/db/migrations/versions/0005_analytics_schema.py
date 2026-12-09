"""Analytical tables copied from the CPG source CSVs.

Revision ID: 0005_analytics_schema
Revises: 0004_semantic_schema
"""

from alembic import op

revision = "0005_analytics_schema"
down_revision = "0004_semantic_schema"
branch_labels = None
depends_on = None

_TABLES = """
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS analytics.brand (
    brand_id TEXT PRIMARY KEY,
    brand_name TEXT,
    business_unit TEXT
);
CREATE TABLE IF NOT EXISTS analytics.category (
    category_id TEXT PRIMARY KEY,
    category_name TEXT,
    segment TEXT
);
CREATE TABLE IF NOT EXISTS analytics.plant (
    plant_id TEXT PRIMARY KEY,
    plant_name TEXT,
    country TEXT
);
CREATE TABLE IF NOT EXISTS analytics.supplier (
    supplier_id TEXT PRIMARY KEY,
    supplier_name TEXT,
    country TEXT,
    risk_rating TEXT,
    approved TEXT
);
CREATE TABLE IF NOT EXISTS analytics.product (
    product_id TEXT PRIMARY KEY,
    product_name TEXT,
    brand_id TEXT,
    category_id TEXT,
    pack_size_ml TEXT,
    gtin TEXT,
    launch_status TEXT,
    net_weight_g TEXT
);
CREATE TABLE IF NOT EXISTS analytics.raw_material (
    material_id TEXT PRIMARY KEY,
    material_name TEXT,
    material_type TEXT,
    supplier_id TEXT,
    unit_of_measure TEXT,
    hazard_class TEXT
);
CREATE TABLE IF NOT EXISTS analytics.ingredient (
    ingredient_id TEXT PRIMARY KEY,
    ingredient_name TEXT,
    inci_name TEXT,
    material_id TEXT,
    function TEXT
);
CREATE TABLE IF NOT EXISTS analytics.formula (
    formula_id TEXT PRIMARY KEY,
    formula_code TEXT,
    product_id TEXT,
    version TEXT,
    status TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS analytics.formula_ingredient (
    formula_id TEXT,
    ingredient_id TEXT,
    percentage TEXT,
    phase TEXT
);
CREATE TABLE IF NOT EXISTS analytics.packaging_component (
    pack_id TEXT PRIMARY KEY,
    product_id TEXT,
    component_type TEXT,
    material TEXT,
    recyclable TEXT
);
CREATE TABLE IF NOT EXISTS analytics.specification (
    spec_id TEXT PRIMARY KEY,
    product_id TEXT,
    spec_type TEXT,
    target_value TEXT,
    unit TEXT,
    approved TEXT
);
CREATE TABLE IF NOT EXISTS analytics.claim (
    claim_id TEXT PRIMARY KEY,
    product_id TEXT,
    claim_text TEXT,
    claim_type TEXT,
    approved TEXT
);
CREATE TABLE IF NOT EXISTS analytics.production_order (
    production_order_id TEXT PRIMARY KEY,
    product_id TEXT,
    plant_id TEXT,
    quantity TEXT,
    order_date TEXT,
    status TEXT
);
CREATE TABLE IF NOT EXISTS analytics.batch (
    batch_id TEXT PRIMARY KEY,
    production_order_id TEXT,
    formula_id TEXT,
    manufacture_date TEXT,
    quantity_kg TEXT,
    disposition TEXT
);
CREATE TABLE IF NOT EXISTS analytics.quality_check (
    qc_id TEXT PRIMARY KEY,
    batch_id TEXT,
    check_type TEXT,
    result TEXT,
    measured_value TEXT,
    spec_min TEXT,
    spec_max TEXT
);
CREATE TABLE IF NOT EXISTS analytics.trial (
    trial_id TEXT PRIMARY KEY,
    formula_id TEXT,
    trial_type TEXT,
    trial_date TEXT,
    outcome TEXT
);
CREATE TABLE IF NOT EXISTS analytics.trial_result (
    result_id TEXT PRIMARY KEY,
    trial_id TEXT,
    metric TEXT,
    measured_value TEXT,
    unit TEXT,
    pass_fail TEXT
);
"""


def upgrade() -> None:
    op.execute(_TABLES)


def downgrade() -> None:
    for name in (
        "trial_result", "trial", "quality_check", "batch", "production_order",
        "claim", "specification", "packaging_component", "formula_ingredient",
        "formula", "ingredient", "raw_material", "product", "supplier", "plant",
        "category", "brand",
    ):
        op.execute(f"DROP TABLE IF EXISTS analytics.{name}")
    op.execute("DROP SCHEMA IF EXISTS analytics")
