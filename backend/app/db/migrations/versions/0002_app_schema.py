"""App users, conversations, report instances, and the audit log.

Revision ID: 0002_app_schema
Revises: 0001_extensions
"""

from alembic import op

revision = "0002_app_schema"
down_revision = "0001_extensions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS app")
    op.execute("CREATE SCHEMA IF NOT EXISTS audit")
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.app_user (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            email TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('director', 'manager', 'reviewer', 'viewer')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.role_scope (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            role TEXT NOT NULL,
            org_unit TEXT NOT NULL,
            UNIQUE (tenant_id, role, org_unit)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.conversation (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id TEXT NOT NULL DEFAULT 'default',
            user_id TEXT NOT NULL REFERENCES app.app_user(id),
            ontology_id TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT 'New chat',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.conversation_turn (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            conversation_id UUID NOT NULL REFERENCES app.conversation(id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE app.approval_state AS ENUM ('draft', 'reviewed', 'approved', 'exported');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.report_instance (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id TEXT NOT NULL DEFAULT 'default',
            blueprint_id TEXT NOT NULL,
            blueprint_version TEXT NOT NULL,
            blueprint_hash TEXT NOT NULL,
            data_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
            narrative JSONB NOT NULL DEFAULT '{}'::jsonb,
            chart_specs JSONB NOT NULL DEFAULT '{}'::jsonb,
            research_notes JSONB NOT NULL DEFAULT '[]'::jsonb,
            approval_state app.approval_state NOT NULL DEFAULT 'draft',
            created_by TEXT,
            approved_by TEXT,
            exported_by TEXT,
            trace_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS app.user_preference (
            user_id TEXT PRIMARY KEY REFERENCES app.app_user(id),
            tenant_id TEXT NOT NULL DEFAULT 'default',
            prefs JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS audit.query_log (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            trace_id TEXT,
            question TEXT,
            intent TEXT,
            sql_hash TEXT,
            row_count INTEGER,
            latency_ms INTEGER,
            presentation TEXT,
            report_version TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit.query_log")
    op.execute("DROP TABLE IF EXISTS app.user_preference")
    op.execute("DROP TABLE IF EXISTS app.report_instance")
    op.execute("DROP TYPE IF EXISTS app.approval_state")
    op.execute("DROP TABLE IF EXISTS app.conversation_turn")
    op.execute("DROP TABLE IF EXISTS app.conversation")
    op.execute("DROP TABLE IF EXISTS app.role_scope")
    op.execute("DROP TABLE IF EXISTS app.app_user")
    op.execute("DROP SCHEMA IF EXISTS audit")
    op.execute("DROP SCHEMA IF EXISTS app")
