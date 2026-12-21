"""Create customers, sales orders, and goods issues tables

Revision ID: 0012_create_sales_orders
Revises: 0011_create_purchase_orders
Create Date: 2026-12-21 08:15:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_create_sales_orders"
down_revision: str | None = "0011_create_purchase_orders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SO_STATUSES_SQL = (
    "'DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIALLY_FULFILLED', 'FULLY_FULFILLED', 'CANCELLED'"
)
_DISCOUNT_TYPES_SQL = "'NONE', 'PERCENT', 'AMOUNT'"
_GI_STATUSES_SQL = "'POSTED', 'REVERSED'"
_HISTORY_ACTIONS_SQL = (
    "'CREATED', 'UPDATED', 'SUBMITTED', 'APPROVED', 'CANCELLED', 'GOODS_ISSUED'"
)


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("contact_person", sa.String(length=200), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("shipping_address", sa.Text(), nullable=True),
        sa.Column("tax_id", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "code", name="uq_customers_company_code"),
        sa.UniqueConstraint("company_id", "id", name="uq_customers_company_id"),
    )
    op.create_index("ix_customers_company_id", "customers", ["company_id"])
    op.create_index("ix_customers_code", "customers", ["code"])

    op.create_table(
        "sales_order_sequences",
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("so_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("gi_next_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("company_id"),
    )

    op.create_table(
        "sales_orders",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("so_number", sa.String(length=40), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("requested_delivery_date", sa.Date(), nullable=True),
        sa.Column("currency_code", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column("customer_reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=30), server_default="DRAFT", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("delivery_instructions", sa.Text(), nullable=True),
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
        sa.Column("insufficient_stock_override", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("approval_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"status IN ({_SO_STATUSES_SQL})", name="ck_sales_orders_status_valid"),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_sales_orders_subtotal_non_negative"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_sales_orders_discount_non_negative"),
        sa.CheckConstraint("tax_amount >= 0", name="ck_sales_orders_tax_non_negative"),
        sa.CheckConstraint("grand_total >= 0", name="ck_sales_orders_grand_total_non_negative"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "customer_id"],
            ["customers.company_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_sales_orders_company_customer",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_sales_orders_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cancelled_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["override_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "so_number", name="uq_sales_orders_company_so_number"),
        sa.UniqueConstraint("company_id", "id", name="uq_sales_orders_company_id"),
    )
    op.create_index("ix_sales_orders_company_id", "sales_orders", ["company_id"])
    op.create_index("ix_sales_orders_so_number", "sales_orders", ["so_number"])
    op.create_index("ix_sales_orders_company_status", "sales_orders", ["company_id", "status"])
    op.create_index("ix_sales_orders_company_warehouse", "sales_orders", ["company_id", "warehouse_id"])
    op.create_index("ix_sales_orders_company_customer", "sales_orders", ["company_id", "customer_id"])
    op.create_index("ix_sales_orders_company_order_date", "sales_orders", ["company_id", "order_date"])
    op.create_index("ix_sales_orders_company_req_date", "sales_orders", ["company_id", "requested_delivery_date"])
    op.create_index(
        "uq_sales_orders_company_approval_idem",
        "sales_orders",
        ["company_id", "approval_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("approval_idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("approval_idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "sales_order_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("uom", sa.String(length=50), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("reserved_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("fulfilled_qty", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("discount_type", sa.String(length=10), server_default="NONE", nullable=False),
        sa.Column("discount_value", sa.Numeric(precision=18, scale=4), server_default="0", nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("tax_percent", sa.Numeric(precision=7, scale=4), server_default="0", nullable=False),
        sa.Column("line_subtotal", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("tax_amount", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("line_total", sa.Numeric(precision=18, scale=2), server_default="0", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(f"discount_type IN ({_DISCOUNT_TYPES_SQL})", name="ck_so_lines_discount_type_valid"),
        sa.CheckConstraint("ordered_qty > 0", name="ck_so_lines_ordered_qty_positive"),
        sa.CheckConstraint("reserved_qty >= 0", name="ck_so_lines_reserved_non_negative"),
        sa.CheckConstraint("fulfilled_qty >= 0", name="ck_so_lines_fulfilled_non_negative"),
        sa.CheckConstraint("unit_price >= 0", name="ck_so_lines_unit_price_non_negative"),
        sa.CheckConstraint("discount_value >= 0", name="ck_so_lines_discount_value_non_negative"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_so_lines_discount_amount_non_negative"),
        sa.CheckConstraint("tax_percent >= 0 AND tax_percent <= 100", name="ck_so_lines_tax_percent_range"),
        sa.CheckConstraint("line_subtotal >= 0", name="ck_so_lines_subtotal_non_negative"),
        sa.CheckConstraint("tax_amount >= 0", name="ck_so_lines_tax_amount_non_negative"),
        sa.CheckConstraint("line_total >= 0", name="ck_so_lines_total_non_negative"),
        sa.ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_so_lines_company_so",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_so_lines_company_product",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sales_order_id", "line_number", name="uq_so_lines_so_line_number"),
        sa.UniqueConstraint("company_id", "sales_order_id", "id", name="uq_so_lines_company_so_id"),
    )
    op.create_index("ix_so_lines_company_product", "sales_order_lines", ["company_id", "product_id"])
    op.create_index("ix_so_lines_so_id", "sales_order_lines", ["sales_order_id"])

    op.create_table(
        "sales_order_history",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"action IN ({_HISTORY_ACTIONS_SQL})", name="ck_so_history_action_valid"),
        sa.ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_so_history_company_so",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_so_history_so_created", "sales_order_history", ["sales_order_id", "created_at"])

    op.create_table(
        "goods_issues",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("issue_number", sa.String(length=40), nullable=False),
        sa.Column("issue_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="POSTED", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("issued_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"status IN ({_GI_STATUSES_SQL})", name="ck_goods_issues_status_valid"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_goods_issues_company_so",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_goods_issues_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["issued_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "issue_number", name="uq_goods_issues_company_issue_number"),
        sa.UniqueConstraint("company_id", "sales_order_id", "id", name="uq_goods_issues_company_so_id"),
    )
    op.create_index("ix_goods_issues_company_id", "goods_issues", ["company_id"])
    op.create_index("ix_goods_issues_issue_number", "goods_issues", ["issue_number"])
    op.create_index("ix_goods_issues_company_so", "goods_issues", ["company_id", "sales_order_id"])
    op.create_index("ix_goods_issues_company_warehouse_date", "goods_issues", ["company_id", "warehouse_id", "issue_date"])
    op.create_index(
        "uq_goods_issues_company_idempotency_key",
        "goods_issues",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "goods_issue_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_issue_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("issued_qty", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("issued_qty > 0", name="ck_gi_lines_issued_qty_positive"),
        sa.ForeignKeyConstraint(
            ["company_id", "sales_order_id", "goods_issue_id"],
            ["goods_issues.company_id", "goods_issues.sales_order_id", "goods_issues.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_so_issue",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "sales_order_id", "sales_order_line_id"],
            ["sales_order_lines.company_id", "sales_order_lines.sales_order_id", "sales_order_lines.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_so_line",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_product",
        ),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("goods_issue_id", "sales_order_line_id", name="uq_gi_lines_issue_so_line"),
    )
    op.create_index("ix_gi_lines_issue_id", "goods_issue_lines", ["goods_issue_id"])
    op.create_index("ix_gi_lines_company_product", "goods_issue_lines", ["company_id", "product_id"])


def downgrade() -> None:
    op.drop_index("ix_gi_lines_company_product", table_name="goods_issue_lines")
    op.drop_index("ix_gi_lines_issue_id", table_name="goods_issue_lines")
    op.drop_table("goods_issue_lines")

    op.drop_index("uq_goods_issues_company_idempotency_key", table_name="goods_issues")
    op.drop_index("ix_goods_issues_company_warehouse_date", table_name="goods_issues")
    op.drop_index("ix_goods_issues_company_so", table_name="goods_issues")
    op.drop_index("ix_goods_issues_issue_number", table_name="goods_issues")
    op.drop_index("ix_goods_issues_company_id", table_name="goods_issues")
    op.drop_table("goods_issues")

    op.drop_index("ix_so_history_so_created", table_name="sales_order_history")
    op.drop_table("sales_order_history")

    op.drop_index("ix_so_lines_so_id", table_name="sales_order_lines")
    op.drop_index("ix_so_lines_company_product", table_name="sales_order_lines")
    op.drop_table("sales_order_lines")

    op.drop_index("uq_sales_orders_company_approval_idem", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_req_date", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_order_date", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_customer", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_warehouse", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_status", table_name="sales_orders")
    op.drop_index("ix_sales_orders_so_number", table_name="sales_orders")
    op.drop_index("ix_sales_orders_company_id", table_name="sales_orders")
    op.drop_table("sales_orders")

    op.drop_table("sales_order_sequences")

    op.drop_index("ix_customers_code", table_name="customers")
    op.drop_index("ix_customers_company_id", table_name="customers")
    op.drop_table("customers")
