"""Apache AGE graph for shallow relationship queries.

Revision ID: 0007_graph_schema
Revises: 0006_semantic_views
"""

from alembic import op

revision = "0007_graph_schema"
down_revision = "0006_semantic_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS graph")
    op.execute("LOAD 'age'")
    op.execute('SET search_path = ag_catalog, "$user", public')
    # create_graph raises if the graph already exists
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM ag_catalog.ag_graph WHERE name = 'strata_kg') THEN
                PERFORM ag_catalog.create_graph('strata_kg');
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("LOAD 'age'")
    op.execute("SELECT ag_catalog.drop_graph('strata_kg', true)")
    op.execute("DROP SCHEMA IF EXISTS graph")
