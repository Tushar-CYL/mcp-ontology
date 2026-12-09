"""Vector index for glossary embeddings.

Revision ID: 0010_pgvector_indexes
Revises: 0009_rls_policies
"""

from alembic import op

revision = "0010_pgvector_indexes"
down_revision = "0009_rls_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX IF NOT EXISTS glossary_term_embedding_hnsw
        ON semantic.glossary_term
        USING hnsw (embedding vector_cosine_ops)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS semantic.glossary_term_embedding_hnsw")
