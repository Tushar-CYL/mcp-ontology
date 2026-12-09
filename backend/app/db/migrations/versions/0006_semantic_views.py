"""Read-only semantic views. These are the only objects reporting_ro may read.

Revision ID: 0006_semantic_views
Revises: 0005_analytics_schema
"""

from alembic import op

revision = "0006_semantic_views"
down_revision = "0005_analytics_schema"
branch_labels = None
depends_on = None

_VIEWS = (
    "brand", "category", "plant", "supplier", "product", "raw_material",
    "ingredient", "formula", "formula_ingredient", "packaging_component",
    "specification", "claim", "production_order", "batch", "quality_check",
    "trial", "trial_result",
)


def upgrade() -> None:
    for name in _VIEWS:
        op.execute(
            f"CREATE OR REPLACE VIEW semantic.v_{name} AS "
            f"SELECT * FROM analytics.{name}"
        )
    op.execute("""
        CREATE OR REPLACE VIEW semantic.v_formula_ingredient_link AS
        SELECT fi.formula_id, fi.ingredient_id, fi.percentage, fi.phase,
               f.formula_code, f.product_id, f.status
        FROM analytics.formula_ingredient fi
        JOIN analytics.formula f ON f.formula_id = fi.formula_id
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS semantic.v_formula_ingredient_link")
    for name in reversed(_VIEWS):
        op.execute(f"DROP VIEW IF EXISTS semantic.v_{name}")
