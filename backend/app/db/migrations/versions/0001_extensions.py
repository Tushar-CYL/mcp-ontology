"""Require reporting extensions. Missing ones fail with an install note.

Revision ID: 0001_extensions
Revises:
Create Date: 2026-12-03
"""

from alembic import op

revision = "0001_extensions"
down_revision = None
branch_labels = None
depends_on = None

_REQUIRED = ("vector", "pg_trgm", "age", "pg_textsearch", "pgcrypto")

_NOTES = {
    "vector": "Install pgvector for PostgreSQL 17 (image pgvector/pgvector:pg17, or postgresql-17-pgvector).",
    "pg_trgm": "Install postgresql-contrib (extension pg_trgm).",
    "age": "Install Apache AGE for PostgreSQL 17 (package postgresql-17-age) and add it to shared_preload_libraries.",
    "pg_textsearch": "Install the pg_textsearch extension built for PostgreSQL 17 (BM25). It is required and is not skipped.",
    "pgcrypto": "Install postgresql-contrib (extension pgcrypto).",
}


def upgrade() -> None:
    conn = op.get_bind()
    missing = []
    for name in _REQUIRED:
        found = conn.exec_driver_sql(
            "SELECT 1 FROM pg_available_extensions WHERE name = %s",
            (name,),
        ).first()
        if not found:
            missing.append(f"{name}: {_NOTES[name]}")
    if missing:
        raise RuntimeError(
            "Phase 1 cannot continue. PostgreSQL is missing required extensions:\n- "
            + "\n- ".join(missing)
        )
    with op.get_context().autocommit_block():
        for name in _REQUIRED:
            op.execute(f"CREATE EXTENSION IF NOT EXISTS {name}")


def downgrade() -> None:
    for name in reversed(_REQUIRED):
        op.execute(f"DROP EXTENSION IF EXISTS {name}")
