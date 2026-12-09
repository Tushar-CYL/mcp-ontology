"""Ontology catalogue tables. No metric values live here.

Revision ID: 0003_ontology_schema
Revises: 0002_app_schema
"""

from alembic import op

revision = "0003_ontology_schema"
down_revision = "0002_app_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS ontology")
    op.execute("""
        CREATE TABLE IF NOT EXISTS ontology.ontology_class (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            ontology_id TEXT NOT NULL,
            label TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            source_table TEXT,
            record_count BIGINT
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS ontology.ontology_property (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            class_id TEXT NOT NULL REFERENCES ontology.ontology_class(id),
            label TEXT NOT NULL,
            column_name TEXT NOT NULL,
            meaning TEXT NOT NULL DEFAULT ''
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS ontology.ontology_constraint (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            from_class TEXT NOT NULL,
            to_class TEXT NOT NULL,
            label TEXT NOT NULL,
            data_proved BOOLEAN NOT NULL DEFAULT false
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS ontology.ontology_synonym (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            class_id TEXT NOT NULL REFERENCES ontology.ontology_class(id),
            synonym TEXT NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ontology.ontology_synonym")
    op.execute("DROP TABLE IF EXISTS ontology.ontology_constraint")
    op.execute("DROP TABLE IF EXISTS ontology.ontology_property")
    op.execute("DROP TABLE IF EXISTS ontology.ontology_class")
    op.execute("DROP SCHEMA IF EXISTS ontology")
