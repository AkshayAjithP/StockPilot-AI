"""Create RAG knowledge base tables with pgvector support.

Revision ID: 0030_rag_knowledge_base
Revises: 0029_phase3c_reports_fx_images
Create Date: 2026-12-24

Additive migration kept strictly isolated from operational/inventory tables.
Initially only GLOBAL documents are ingested, while the CHECK constraint keeps
future TENANT and USER scopes extensible.

Embedding dimension: 1536 (verified live on OpenRouter for
`openai/text-embedding-3-small`, compatible with pgvector HNSW cosine index).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_rag_knowledge_base"
down_revision: str | None = "0029_phase3c_reports_fx_images"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIM = 1536


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "ai_knowledge_documents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("document_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "owner_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("source_filename", sa.String(length=255), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_dim", sa.Integer(), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("document_code", name="uq_ai_knowledge_documents_code"),
        sa.CheckConstraint(
            "scope IN ('GLOBAL', 'TENANT', 'USER')",
            name="ck_ai_knowledge_documents_scope_valid",
        ),
        sa.CheckConstraint(
            "page_count > 0",
            name="ck_ai_knowledge_documents_page_count_pos",
        ),
        sa.CheckConstraint(
            "embedding_dim > 0",
            name="ck_ai_knowledge_documents_embedding_dim_pos",
        ),
        sa.CheckConstraint(
            "(scope = 'GLOBAL' AND company_id IS NULL AND owner_user_id IS NULL) OR "
            "(scope = 'TENANT' AND company_id IS NOT NULL AND owner_user_id IS NULL) OR "
            "(scope = 'USER' AND company_id IS NOT NULL AND owner_user_id IS NOT NULL)",
            name="ck_ai_knowledge_documents_scope_owner",
        ),
    )

    op.create_index(
        "ix_ai_docs_scope_company",
        "ai_knowledge_documents",
        ["scope", "company_id"],
        unique=False,
    )

    if is_pg:
        op.execute(
            f"""
            CREATE TABLE ai_knowledge_chunks (
                id UUID PRIMARY KEY,
                document_id UUID NOT NULL REFERENCES ai_knowledge_documents(id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
                section_heading VARCHAR(255) NULL,
                page_start INTEGER NOT NULL CHECK (page_start > 0),
                page_end INTEGER NOT NULL CHECK (page_end >= page_start),
                content TEXT NOT NULL,
                content_sha256 VARCHAR(64) NOT NULL,
                token_estimate INTEGER NOT NULL CHECK (token_estimate >= 0),
                embedding vector({EMBEDDING_DIM}) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT uq_ai_knowledge_chunks_doc_idx UNIQUE (document_id, chunk_index)
            );
            """
        )
        op.create_index(
            "ix_ai_chunks_document_id",
            "ai_knowledge_chunks",
            ["document_id"],
            unique=False,
        )
        op.execute(
            """
            CREATE INDEX ix_ai_chunks_embedding_hnsw
            ON ai_knowledge_chunks
            USING hnsw (embedding vector_cosine_ops);
            """
        )
    else:
        # SQLite fallback for isolated unit tests (stores embedding as JSON text)
        op.create_table(
            "ai_knowledge_chunks",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "document_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("ai_knowledge_documents.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("section_heading", sa.String(length=255), nullable=True),
            sa.Column("page_start", sa.Integer(), nullable=False),
            sa.Column("page_end", sa.Integer(), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("content_sha256", sa.String(length=64), nullable=False),
            sa.Column("token_estimate", sa.Integer(), nullable=False),
            sa.Column("embedding", sa.JSON(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint("document_id", "chunk_index", name="uq_ai_knowledge_chunks_doc_idx"),
            sa.CheckConstraint("chunk_index >= 0", name="ck_ai_knowledge_chunks_idx_non_neg"),
            sa.CheckConstraint("page_start > 0", name="ck_ai_knowledge_chunks_page_start_pos"),
            sa.CheckConstraint("page_end >= page_start", name="ck_ai_knowledge_chunks_page_range"),
            sa.CheckConstraint("token_estimate >= 0", name="ck_ai_knowledge_chunks_tokens_non_neg"),
        )
        op.create_index(
            "ix_ai_chunks_document_id",
            "ai_knowledge_chunks",
            ["document_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("DROP INDEX IF EXISTS ix_ai_chunks_embedding_hnsw;")
    op.drop_index("ix_ai_chunks_document_id", table_name="ai_knowledge_chunks")
    op.drop_table("ai_knowledge_chunks")

    op.drop_index("ix_ai_docs_scope_company", table_name="ai_knowledge_documents")
    op.drop_table("ai_knowledge_documents")
