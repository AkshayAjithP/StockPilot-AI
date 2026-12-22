"""Create document_reversals table for G-08 GRN and GI Reversals.

Revision ID: 0021_document_reversals
Revises: 0020_stock_adjustment_approvals
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "0021_document_reversals"
down_revision: str | None = "0020_stock_adjustment_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_reversals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_type", sa.String(length=32), nullable=False),
        sa.Column("original_document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("original_document_number", sa.String(length=64), nullable=False),
        sa.Column("reversal_number", sa.String(length=64), nullable=False),
        sa.Column("parent_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("parent_order_number", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reversed_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "line_summary_json",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_document_reversals_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["reversed_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("company_id", "reversal_number", name="uq_document_reversals_company_number"),
        sa.UniqueConstraint(
            "company_id",
            "document_type",
            "original_document_id",
            name="uq_document_reversals_original_doc",
        ),
        sa.CheckConstraint(
            "document_type IN ('GOODS_RECEIPT', 'GOODS_ISSUE')",
            name="ck_document_reversals_doc_type",
        ),
        sa.CheckConstraint("status IN ('REVERSED')", name="ck_document_reversals_status"),
    )
    op.create_index("ix_document_reversals_company_id", "document_reversals", ["company_id"])
    op.create_index(
        "ix_document_reversals_company_type_at",
        "document_reversals",
        ["company_id", "document_type", "reversed_at"],
    )
    op.create_index(
        "ix_document_reversals_company_wh",
        "document_reversals",
        ["company_id", "warehouse_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_document_reversals_company_wh", table_name="document_reversals")
    op.drop_index("ix_document_reversals_company_type_at", table_name="document_reversals")
    op.drop_index("ix_document_reversals_company_id", table_name="document_reversals")
    op.drop_table("document_reversals")
