"""Create stock transfers, dispatches, and receipts tables

Revision ID: 0013_create_stock_transfers
Revises: 0012_create_sales_orders
Create Date: 2026-12-21 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_create_stock_transfers"
down_revision: str | None = "0012_create_sales_orders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUSES_SQL = "'DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIALLY_RECEIVED', 'FULLY_RECEIVED', 'CANCELLED'"
_HISTORY_SQL = "'CREATED', 'UPDATED', 'SUBMITTED', 'APPROVED', 'CANCELLED', 'DISPATCHED', 'RECEIPT_POSTED'"


def upgrade() -> None:
    op.create_table(
        "stock_transfer_sequences",
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("dispatch_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("receipt_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("company_id"),
    )

    op.create_table(
        "stock_transfers",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("destination_warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_number", sa.String(length=40), nullable=False),
        sa.Column("transfer_date", sa.Date(), nullable=False),
        sa.Column("expected_arrival_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=30), server_default="DRAFT", nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("submitted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("dispatched_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("received_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cancelled_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source_warehouse_id <> destination_warehouse_id", name="ck_stock_transfers_diff_warehouses"),
        sa.CheckConstraint(f"status IN ({_STATUSES_SQL})", name="ck_stock_transfers_status_valid"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "source_warehouse_id"], ["warehouses.company_id", "warehouses.id"], ondelete="RESTRICT", name="fk_stock_transfers_company_src_wh"),
        sa.ForeignKeyConstraint(["company_id", "destination_warehouse_id"], ["warehouses.company_id", "warehouses.id"], ondelete="RESTRICT", name="fk_stock_transfers_company_dst_wh"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dispatched_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["received_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cancelled_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "transfer_number", name="uq_stock_transfers_company_number"),
        sa.UniqueConstraint("company_id", "id", name="uq_stock_transfers_company_id"),
    )
    op.create_index("ix_stock_transfers_company_id", "stock_transfers", ["company_id"])
    op.create_index("ix_stock_transfers_transfer_number", "stock_transfers", ["transfer_number"])
    op.create_index("ix_stock_transfers_company_status", "stock_transfers", ["company_id", "status"])
    op.create_index("ix_stock_transfers_company_src_wh", "stock_transfers", ["company_id", "source_warehouse_id"])
    op.create_index("ix_stock_transfers_company_dst_wh", "stock_transfers", ["company_id", "destination_warehouse_id"])
    op.create_index("ix_stock_transfers_company_date", "stock_transfers", ["company_id", "transfer_date"])

    op.create_table(
        "stock_transfer_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("uom", sa.String(length=50), nullable=False),
        sa.Column("requested_qty", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("approved_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("dispatched_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("received_accepted_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("received_rejected_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.CheckConstraint("requested_qty > 0", name="ck_st_lines_requested_positive"),
        sa.CheckConstraint("approved_qty >= 0", name="ck_st_lines_approved_non_negative"),
        sa.CheckConstraint("dispatched_qty >= 0", name="ck_st_lines_dispatched_non_negative"),
        sa.CheckConstraint("received_accepted_qty >= 0", name="ck_st_lines_rec_accepted_non_negative"),
        sa.CheckConstraint("received_rejected_qty >= 0", name="ck_st_lines_rec_rejected_non_negative"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id"], ["stock_transfers.company_id", "stock_transfers.id"], ondelete="RESTRICT", name="fk_st_lines_company_transfer"),
        sa.ForeignKeyConstraint(["company_id", "product_id"], ["products.company_id", "products.id"], ondelete="RESTRICT", name="fk_st_lines_company_product"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transfer_id", "line_number", name="uq_st_lines_transfer_line_number"),
        sa.UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_lines_company_transfer_id"),
    )
    op.create_index("ix_st_lines_transfer_id", "stock_transfer_lines", ["transfer_id"])
    op.create_index("ix_st_lines_company_product", "stock_transfer_lines", ["company_id", "product_id"])

    op.create_table(
        "stock_transfer_history",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"action IN ({_HISTORY_SQL})", name="ck_st_history_action_valid"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id"], ["stock_transfers.company_id", "stock_transfers.id"], ondelete="RESTRICT", name="fk_st_history_company_transfer"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_st_history_transfer_created", "stock_transfer_history", ["transfer_id", "created_at"])

    op.create_table(
        "stock_transfer_dispatches",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dispatch_number", sa.String(length=40), nullable=False),
        sa.Column("dispatch_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dispatched_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("override_used", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id"], ["stock_transfers.company_id", "stock_transfers.id"], ondelete="RESTRICT", name="fk_st_dispatches_company_transfer"),
        sa.ForeignKeyConstraint(["dispatched_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["override_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "dispatch_number", name="uq_st_dispatches_company_number"),
        sa.UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_dispatches_company_transfer_id"),
    )
    op.create_index("ix_st_dispatches_company_id", "stock_transfer_dispatches", ["company_id"])
    op.create_index("ix_st_dispatches_dispatch_number", "stock_transfer_dispatches", ["dispatch_number"])
    op.create_index(
        "uq_st_dispatches_company_idem",
        "stock_transfer_dispatches",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "stock_transfer_dispatch_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dispatch_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dispatched_qty", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("dispatched_qty > 0", name="ck_st_dispatch_lines_qty_positive"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id", "dispatch_id"], ["stock_transfer_dispatches.company_id", "stock_transfer_dispatches.transfer_id", "stock_transfer_dispatches.id"], ondelete="RESTRICT", name="fk_st_dispatch_lines_dispatch"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id", "transfer_line_id"], ["stock_transfer_lines.company_id", "stock_transfer_lines.transfer_id", "stock_transfer_lines.id"], ondelete="RESTRICT", name="fk_st_dispatch_lines_line"),
        sa.ForeignKeyConstraint(["company_id", "product_id"], ["products.company_id", "products.id"], ondelete="RESTRICT", name="fk_st_dispatch_lines_product"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dispatch_id", "transfer_line_id", name="uq_st_dispatch_lines_pair"),
    )

    op.create_table(
        "stock_transfer_receipts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("destination_warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("receipt_number", sa.String(length=40), nullable=False),
        sa.Column("receipt_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id"], ["stock_transfers.company_id", "stock_transfers.id"], ondelete="RESTRICT", name="fk_st_receipts_company_transfer"),
        sa.ForeignKeyConstraint(["company_id", "destination_warehouse_id"], ["warehouses.company_id", "warehouses.id"], ondelete="RESTRICT", name="fk_st_receipts_company_dst_wh"),
        sa.ForeignKeyConstraint(["received_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "receipt_number", name="uq_st_receipts_company_number"),
        sa.UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_receipts_company_transfer_id"),
    )
    op.create_index("ix_st_receipts_company_id", "stock_transfer_receipts", ["company_id"])
    op.create_index("ix_st_receipts_receipt_number", "stock_transfer_receipts", ["receipt_number"])
    op.create_index(
        "uq_st_receipts_company_idem",
        "stock_transfer_receipts",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "stock_transfer_receipt_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("receipt_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transfer_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("accepted_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("rejected_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("accepted_qty >= 0", name="ck_st_receipt_lines_accepted_non_negative"),
        sa.CheckConstraint("rejected_qty >= 0", name="ck_st_receipt_lines_rejected_non_negative"),
        sa.CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_st_receipt_lines_total_positive"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id", "receipt_id"], ["stock_transfer_receipts.company_id", "stock_transfer_receipts.transfer_id", "stock_transfer_receipts.id"], ondelete="RESTRICT", name="fk_st_receipt_lines_receipt"),
        sa.ForeignKeyConstraint(["company_id", "transfer_id", "transfer_line_id"], ["stock_transfer_lines.company_id", "stock_transfer_lines.transfer_id", "stock_transfer_lines.id"], ondelete="RESTRICT", name="fk_st_receipt_lines_line"),
        sa.ForeignKeyConstraint(["company_id", "product_id"], ["products.company_id", "products.id"], ondelete="RESTRICT", name="fk_st_receipt_lines_product"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("receipt_id", "transfer_line_id", name="uq_st_receipt_lines_pair"),
    )


def downgrade() -> None:
    op.drop_table("stock_transfer_receipt_lines")
    op.drop_index("uq_st_receipts_company_idem", table_name="stock_transfer_receipts")
    op.drop_index("ix_st_receipts_receipt_number", table_name="stock_transfer_receipts")
    op.drop_index("ix_st_receipts_company_id", table_name="stock_transfer_receipts")
    op.drop_table("stock_transfer_receipts")

    op.drop_table("stock_transfer_dispatch_lines")
    op.drop_index("uq_st_dispatches_company_idem", table_name="stock_transfer_dispatches")
    op.drop_index("ix_st_dispatches_dispatch_number", table_name="stock_transfer_dispatches")
    op.drop_index("ix_st_dispatches_company_id", table_name="stock_transfer_dispatches")
    op.drop_table("stock_transfer_dispatches")

    op.drop_index("ix_st_history_transfer_created", table_name="stock_transfer_history")
    op.drop_table("stock_transfer_history")

    op.drop_index("ix_st_lines_company_product", table_name="stock_transfer_lines")
    op.drop_index("ix_st_lines_transfer_id", table_name="stock_transfer_lines")
    op.drop_table("stock_transfer_lines")

    op.drop_index("ix_stock_transfers_company_date", table_name="stock_transfers")
    op.drop_index("ix_stock_transfers_company_dst_wh", table_name="stock_transfers")
    op.drop_index("ix_stock_transfers_company_src_wh", table_name="stock_transfers")
    op.drop_index("ix_stock_transfers_company_status", table_name="stock_transfers")
    op.drop_index("ix_stock_transfers_transfer_number", table_name="stock_transfers")
    op.drop_index("ix_stock_transfers_company_id", table_name="stock_transfers")
    op.drop_table("stock_transfers")

    op.drop_table("stock_transfer_sequences")
