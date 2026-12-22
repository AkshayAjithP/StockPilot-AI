"""Create stock_adjustment_requests table for G-07 Stock Adjustment Approval.

Revision ID: 0020_stock_adjustment_approvals
Revises: 0019_session_last_activity
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_stock_adjustment_approvals"
down_revision: str | None = "0019_session_last_activity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_adjustment_requests",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_number", sa.String(length=64), nullable=False),
        sa.Column("adjustment_type", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("quantity_delta", sa.Numeric(18, 4), nullable=False),
        sa.Column("system_on_hand_at_request", sa.Numeric(18, 4), nullable=False),
        sa.Column("system_reserved_at_request", sa.Numeric(18, 4), nullable=False),
        sa.Column("expected_on_hand_after", sa.Numeric(18, 4), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_notes", sa.Text(), nullable=True),
        sa.Column("stock_adjustment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_adj_requests_company_warehouse",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_adj_requests_company_product",
        ),
        sa.ForeignKeyConstraint(["requested_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["stock_adjustment_id"], ["stock_adjustments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("company_id", "request_number", name="uq_stock_adj_requests_company_number"),
        sa.UniqueConstraint("stock_adjustment_id"),
        sa.UniqueConstraint("ledger_entry_id"),
        sa.CheckConstraint("adjustment_type IN ('INCREASE', 'DECREASE')", name="ck_stock_adj_requests_type"),
        sa.CheckConstraint(
            "status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="ck_stock_adj_requests_status",
        ),
        sa.CheckConstraint(
            "reason_code IN ('CYCLE_COUNT', 'DAMAGED', 'EXPIRED', 'FOUND', 'THEFT_LOSS', 'DATA_CORRECTION')",
            name="ck_stock_adj_requests_reason_code",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_stock_adj_requests_qty_positive"),
        sa.CheckConstraint("quantity_delta != 0", name="ck_stock_adj_requests_delta_nonzero"),
        sa.CheckConstraint("system_on_hand_at_request >= 0", name="ck_stock_adj_requests_sys_on_hand_non_neg"),
    )
    op.create_index("ix_stock_adj_requests_company_id", "stock_adjustment_requests", ["company_id"])
    op.create_index(
        "ix_stock_adj_requests_company_status_submitted",
        "stock_adjustment_requests",
        ["company_id", "status", "submitted_at"],
    )
    op.create_index(
        "ix_stock_adj_requests_company_wh_status",
        "stock_adjustment_requests",
        ["company_id", "warehouse_id", "status"],
    )
    op.create_index(
        "ix_stock_adj_requests_requester",
        "stock_adjustment_requests",
        ["company_id", "requested_by_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_stock_adj_requests_requester", table_name="stock_adjustment_requests")
    op.drop_index("ix_stock_adj_requests_company_wh_status", table_name="stock_adjustment_requests")
    op.drop_index("ix_stock_adj_requests_company_status_submitted", table_name="stock_adjustment_requests")
    op.drop_index("ix_stock_adj_requests_company_id", table_name="stock_adjustment_requests")
    op.drop_table("stock_adjustment_requests")
