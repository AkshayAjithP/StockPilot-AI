"""Add PostgreSQL full-text search generated column and GIN index for hybrid RAG retrieval.

Revision ID: 0031_rag_hybrid_fts
Revises: 0030_rag_knowledge_base
Create Date: 2026-12-24

Additive migration strictly on `ai_knowledge_chunks`.
Uses a GENERATED ALWAYS AS ... STORED `tsvector` column so all existing chunks
are indexed automatically without re-embedding and future inserts remain in sync.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0031_rag_hybrid_fts"
down_revision: str | None = "0030_rag_knowledge_base"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        ALTER TABLE ai_knowledge_chunks
        ADD COLUMN IF NOT EXISTS search_tsv tsvector
        GENERATED ALWAYS AS (
            setweight(to_tsvector('english', coalesce(section_heading, '')), 'A') ||
            setweight(to_tsvector('english', coalesce(content, '')), 'B')
        ) STORED;
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_ai_chunks_search_tsv_gin
        ON ai_knowledge_chunks
        USING gin (search_tsv);
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("DROP INDEX IF EXISTS ix_ai_chunks_search_tsv_gin;")
    op.execute("ALTER TABLE ai_knowledge_chunks DROP COLUMN IF EXISTS search_tsv;")
