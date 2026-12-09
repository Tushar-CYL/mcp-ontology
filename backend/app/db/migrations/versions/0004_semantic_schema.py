"""Semantic metric catalogue. This schema owns what a number means.

Revision ID: 0004_semantic_schema
Revises: 0003_ontology_schema
"""

from alembic import op

revision = "0004_semantic_schema"
down_revision = "0003_ontology_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS semantic")
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.metric_definition (
            metric_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            ontology_id TEXT NOT NULL,
            name TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            unit TEXT,
            base_sql TEXT,
            value_expr TEXT,
            UNIQUE (ontology_id, name)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.metric_version (
            metric_id TEXT NOT NULL REFERENCES semantic.metric_definition(metric_id),
            version INTEGER NOT NULL,
            title TEXT NOT NULL,
            value_expr TEXT,
            certified_at TIMESTAMPTZ,
            PRIMARY KEY (metric_id, version)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.dimension (
            dimension_id TEXT PRIMARY KEY,
            metric_id TEXT NOT NULL REFERENCES semantic.metric_definition(metric_id),
            label TEXT NOT NULL,
            column_name TEXT NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.join_path (
            id BIGSERIAL PRIMARY KEY,
            metric_id TEXT REFERENCES semantic.metric_definition(metric_id),
            from_view TEXT NOT NULL,
            to_view TEXT NOT NULL,
            on_sql TEXT NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.glossary_term (
            term_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            term TEXT NOT NULL,
            definition TEXT NOT NULL DEFAULT '',
            embedding vector(384)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS semantic.sensitivity_flag (
            id BIGSERIAL PRIMARY KEY,
            metric_id TEXT NOT NULL REFERENCES semantic.metric_definition(metric_id),
            sensitivity TEXT NOT NULL DEFAULT 'internal'
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS semantic.sensitivity_flag")
    op.execute("DROP TABLE IF EXISTS semantic.glossary_term")
    op.execute("DROP TABLE IF EXISTS semantic.join_path")
    op.execute("DROP TABLE IF EXISTS semantic.dimension")
    op.execute("DROP TABLE IF EXISTS semantic.metric_version")
    op.execute("DROP TABLE IF EXISTS semantic.metric_definition")
    op.execute("DROP SCHEMA IF EXISTS semantic")
