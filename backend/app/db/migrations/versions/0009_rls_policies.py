"""Force row-level security on tenant-scoped app and ontology tables.

Revision ID: 0009_rls_policies
Revises: 0008_reporting_ro
"""

from alembic import op

revision = "0009_rls_policies"
down_revision = "0008_reporting_ro"
branch_labels = None
depends_on = None

_TABLES = (
    "app.app_user",
    "app.role_scope",
    "app.conversation",
    "app.conversation_turn",
    "app.report_instance",
    "app.user_preference",
    "ontology.ontology_class",
    "ontology.ontology_property",
    "ontology.ontology_constraint",
    "ontology.ontology_synonym",
    "semantic.glossary_term",
    "audit.query_log",
)


def upgrade() -> None:
    for table in _TABLES:
        policy = table.replace(".", "_") + "_tenant"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(f"""
            CREATE POLICY {policy} ON {table}
            USING (tenant_id = current_setting('app.current_tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))
        """)


def downgrade() -> None:
    for table in _TABLES:
        policy = table.replace(".", "_") + "_tenant"
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
