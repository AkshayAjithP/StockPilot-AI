"""Create cycle_count_sessions and cycle_count_lines tables for G-14 Inventory Cycle Counting.

Revision ID: 0022_cycle_counting
Revises: 0021_document_reversals
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_cycle_counting"
down_revision: str | None = "0021_document_reversals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cycle_count_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_number", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("blind_count", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("assigned_counter_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_cycle_count_sessions_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["assigned_counter_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("company_id", "session_number", name="uq_cycle_count_sessions_company_number"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'IN_PROGRESS', 'PENDING_REVIEW', 'COMPLETED', 'CANCELLED')",
            name="ck_cycle_count_sessions_status",
        ),
        sa.CheckConstraint(
            "scope_type IN ('FULL_WAREHOUSE', 'SELECTED_PRODUCTS')",
            name="ck_cycle_count_sessions_scope",
        ),
    )
    op.create_index("ix_cycle_count_sessions_company_id", "cycle_count_sessions", ["company_id"])
    op.create_index(
        "ix_cycle_count_sessions_company_status",
        "cycle_count_sessions",
        ["company_id", "status", "created_at"],
    )
    op.create_index(
        "ix_cycle_count_sessions_company_wh",
        "cycle_count_sessions",
        ["company_id", "warehouse_id"],
    )

    op.create_table(
        "cycle_count_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("uom", sa.String(length=64), nullable=False),
        sa.Column("system_on_hand_snapshot", sa.Numeric(18, 4), nullable=True),
        sa.Column("snapshot_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("counted_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("variance_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("counted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("adjustment_request_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["cycle_count_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_cycle_count_lines_company_product",
        ),
        sa.ForeignKeyConstraint(["counted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["adjustment_request_id"], ["stock_adjustment_requests.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("session_id", "product_id", name="uq_cycle_count_lines_session_product"),
        sa.UniqueConstraint("adjustment_request_id"),
        sa.CheckConstraint(
            "counted_qty IS NULL OR counted_qty >= 0",
            name="ck_cycle_count_lines_counted_non_neg",
        ),
    )
    op.create_index("ix_cycle_count_lines_session", "cycle_count_lines", ["session_id"])
    op.create_index("ix_cycle_count_lines_company_product", "cycle_count_lines", ["company_id", "product_id"])


def downgrade() -> None:
    op.drop_index("ix_cycle_count_lines_company_product", table_name="cycle_count_lines")
    op.drop_index("ix_cycle_count_lines_session", table_name="cycle_count_lines")
    op.drop_table("cycle_count_lines")
    op.drop_index("ix_cycle_count_sessions_company_wh", table_name="cycle_count_sessions")
    op.drop_index("ix_cycle_count_sessions_company_status", table_name="cycle_count_sessions")
    op.drop_index("ix_cycle_count_sessions_company_id", table_name="cycle_count_sessions")
    op.drop_table("cycle_count_sessions")
