"""Create purchase order management and goods receipt tables

Revision ID: 0011_create_purchase_orders
Revises: 0010_create_inventory_management
Create Date: 2026-12-20 17:35:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_create_purchase_orders"
down_revision: str | None = "0010_create_inventory_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PO_STATUSES_SQL = (
    "'DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIALLY_RECEIVED', 'FULLY_RECEIVED', 'CANCELLED'"
)
_DISCOUNT_TYPES_SQL = "'NONE', 'PERCENT', 'AMOUNT'"
_GR_STATUSES_SQL = "'POSTED', 'REVERSED'"
_HISTORY_ACTIONS_SQL = (
    "'CREATED', 'UPDATED', 'SUBMITTED', 'APPROVED', 'CANCELLED', 'RECEIPT_POSTED'"
)


def upgrade() -> None:
    # Prerequisite composite unique constraint on suppliers for cross-company FK enforcement
    op.create_unique_constraint("uq_suppliers_company_id", "suppliers", ["company_id", "id"])

    op.create_table(
        "purchase_order_sequences",
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("po_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("grn_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("company_id"),
    )

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("po_number", sa.String(length=40), nullable=False),
        sa.Column("po_date", sa.Date(), nullable=False),
        sa.Column("expected_delivery_date", sa.Date(), nullable=True),
        sa.Column("currency_code", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column("status", sa.String(length=30), server_default="DRAFT", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("terms", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("subtotal_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("tax_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("grand_total", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("submitted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cancelled_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"status IN ({_PO_STATUSES_SQL})", name="ck_purchase_orders_status_valid"
        ),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_purchase_orders_subtotal_non_negative"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_purchase_orders_discount_non_negative"),
        sa.CheckConstraint("tax_amount >= 0", name="ck_purchase_orders_tax_non_negative"),
        sa.CheckConstraint("grand_total >= 0", name="ck_purchase_orders_grand_total_non_negative"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "supplier_id"],
            ["suppliers.company_id", "suppliers.id"],
            ondelete="RESTRICT",
            name="fk_purchase_orders_company_supplier",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_purchase_orders_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cancelled_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "po_number", name="uq_purchase_orders_company_po_number"),
        sa.UniqueConstraint("company_id", "id", name="uq_purchase_orders_company_id"),
    )
    op.create_index("ix_purchase_orders_company_id", "purchase_orders", ["company_id"])
    op.create_index("ix_purchase_orders_po_number", "purchase_orders", ["po_number"])
    op.create_index("ix_purchase_orders_company_status", "purchase_orders", ["company_id", "status"])
    op.create_index("ix_purchase_orders_company_warehouse", "purchase_orders", ["company_id", "warehouse_id"])
    op.create_index("ix_purchase_orders_company_supplier", "purchase_orders", ["company_id", "supplier_id"])
    op.create_index("ix_purchase_orders_company_po_date", "purchase_orders", ["company_id", "po_date"])
    op.create_index(
        "ix_purchase_orders_company_expected_date",
        "purchase_orders",
        ["company_id", "expected_delivery_date"],
    )

    op.create_table(
        "purchase_order_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("uom", sa.String(length=50), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("discount_type", sa.String(length=10), server_default="NONE", nullable=False),
        sa.Column("discount_value", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("tax_percent", sa.Numeric(precision=7, scale=4), server_default="0", nullable=False),
        sa.Column("line_subtotal", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("tax_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("line_total", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("received_accepted_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("received_rejected_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            f"discount_type IN ({_DISCOUNT_TYPES_SQL})", name="ck_po_lines_discount_type_valid"
        ),
        sa.CheckConstraint("ordered_qty > 0", name="ck_po_lines_ordered_qty_positive"),
        sa.CheckConstraint("unit_price >= 0", name="ck_po_lines_unit_price_non_negative"),
        sa.CheckConstraint("discount_value >= 0", name="ck_po_lines_discount_value_non_negative"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_po_lines_discount_amount_non_negative"),
        sa.CheckConstraint("tax_percent >= 0 AND tax_percent <= 100", name="ck_po_lines_tax_percent_range"),
        sa.CheckConstraint("line_subtotal >= 0", name="ck_po_lines_subtotal_non_negative"),
        sa.CheckConstraint("tax_amount >= 0", name="ck_po_lines_tax_amount_non_negative"),
        sa.CheckConstraint("line_total >= 0", name="ck_po_lines_total_non_negative"),
        sa.CheckConstraint("received_accepted_qty >= 0", name="ck_po_lines_received_accepted_non_negative"),
        sa.CheckConstraint("received_rejected_qty >= 0", name="ck_po_lines_received_rejected_non_negative"),
        sa.ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_po_lines_company_po",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_po_lines_company_product",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("purchase_order_id", "line_number", name="uq_po_lines_po_line_number"),
        sa.UniqueConstraint("company_id", "purchase_order_id", "id", name="uq_po_lines_company_po_id"),
    )
    op.create_index("ix_po_lines_company_product", "purchase_order_lines", ["company_id", "product_id"])
    op.create_index("ix_po_lines_po_id", "purchase_order_lines", ["purchase_order_id"])

    op.create_table(
        "purchase_order_history",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"action IN ({_HISTORY_ACTIONS_SQL})", name="ck_po_history_action_valid"
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_po_history_company_po",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_po_history_po_created", "purchase_order_history", ["purchase_order_id", "created_at"]
    )

    op.create_table(
        "goods_receipts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("receipt_number", sa.String(length=40), nullable=False),
        sa.Column("receipt_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="POSTED", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("received_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("over_receive_override", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("over_receive_reason", sa.Text(), nullable=True),
        sa.Column("override_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"status IN ({_GR_STATUSES_SQL})", name="ck_goods_receipts_status_valid"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_company_po",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["received_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["override_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "receipt_number", name="uq_goods_receipts_company_receipt_number"
        ),
        sa.UniqueConstraint(
            "company_id", "purchase_order_id", "id", name="uq_goods_receipts_company_po_id"
        ),
    )
    op.create_index("ix_goods_receipts_company_id", "goods_receipts", ["company_id"])
    op.create_index("ix_goods_receipts_receipt_number", "goods_receipts", ["receipt_number"])
    op.create_index("ix_goods_receipts_company_po", "goods_receipts", ["company_id", "purchase_order_id"])
    op.create_index(
        "ix_goods_receipts_company_warehouse_date",
        "goods_receipts",
        ["company_id", "warehouse_id", "receipt_date"],
    )
    op.create_index(
        "uq_goods_receipts_company_idempotency_key",
        "goods_receipts",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "goods_receipt_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_receipt_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("accepted_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("rejected_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("accepted_qty >= 0", name="ck_gr_lines_accepted_non_negative"),
        sa.CheckConstraint("rejected_qty >= 0", name="ck_gr_lines_rejected_non_negative"),
        sa.CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_gr_lines_total_positive"),
        sa.ForeignKeyConstraint(
            ["company_id", "purchase_order_id", "goods_receipt_id"],
            ["goods_receipts.company_id", "goods_receipts.purchase_order_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_po_receipt",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "purchase_order_id", "purchase_order_line_id"],
            [
                "purchase_order_lines.company_id",
                "purchase_order_lines.purchase_order_id",
                "purchase_order_lines.id",
            ],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_po_line",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_product",
        ),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "goods_receipt_id", "purchase_order_line_id", name="uq_gr_lines_receipt_po_line"
        ),
    )
    op.create_index("ix_gr_lines_receipt_id", "goods_receipt_lines", ["goods_receipt_id"])
    op.create_index("ix_gr_lines_company_product", "goods_receipt_lines", ["company_id", "product_id"])


def downgrade() -> None:
    op.drop_index("ix_gr_lines_company_product", table_name="goods_receipt_lines")
    op.drop_index("ix_gr_lines_receipt_id", table_name="goods_receipt_lines")
    op.drop_table("goods_receipt_lines")

    op.drop_index("uq_goods_receipts_company_idempotency_key", table_name="goods_receipts")
    op.drop_index("ix_goods_receipts_company_warehouse_date", table_name="goods_receipts")
    op.drop_index("ix_goods_receipts_company_po", table_name="goods_receipts")
    op.drop_index("ix_goods_receipts_receipt_number", table_name="goods_receipts")
    op.drop_index("ix_goods_receipts_company_id", table_name="goods_receipts")
    op.drop_table("goods_receipts")

    op.drop_index("ix_po_history_po_created", table_name="purchase_order_history")
    op.drop_table("purchase_order_history")

    op.drop_index("ix_po_lines_po_id", table_name="purchase_order_lines")
    op.drop_index("ix_po_lines_company_product", table_name="purchase_order_lines")
    op.drop_table("purchase_order_lines")

    op.drop_index("ix_purchase_orders_company_expected_date", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_company_po_date", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_company_supplier", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_company_warehouse", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_company_status", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_po_number", table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_company_id", table_name="purchase_orders")
    op.drop_table("purchase_orders")

    op.drop_table("purchase_order_sequences")

    op.drop_constraint("uq_suppliers_company_id", "suppliers", type_="unique")
