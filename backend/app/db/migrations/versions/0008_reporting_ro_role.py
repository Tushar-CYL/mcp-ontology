"""Read-only role. SELECT on semantic.v_* only.

Revision ID: 0008_reporting_ro
Revises: 0007_graph_schema
"""

from alembic import op

revision = "0008_reporting_ro"
down_revision = "0007_graph_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE ROLE reporting_ro LOGIN PASSWORD 'reporting_ro';
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("GRANT USAGE ON SCHEMA semantic TO reporting_ro")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA semantic TO reporting_ro")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA semantic GRANT SELECT ON TABLES TO reporting_ro")
    op.execute("REVOKE ALL ON SCHEMA analytics FROM reporting_ro")
    op.execute("REVOKE ALL ON SCHEMA app FROM reporting_ro")
    op.execute("REVOKE ALL ON SCHEMA ontology FROM reporting_ro")
    op.execute("REVOKE ALL ON SCHEMA graph FROM reporting_ro")
    op.execute("REVOKE ALL ON SCHEMA audit FROM reporting_ro")


def downgrade() -> None:
    op.execute("DROP OWNED BY reporting_ro")
    op.execute("DROP ROLE IF EXISTS reporting_ro")
