"""Create purchase_returns and sales_returns tables for G-09.

Revision ID: 0024_returns
Revises: 0023_supplier_product_catalogue
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_returns"
down_revision: str | None = "0023_supplier_product_catalogue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "purchase_returns",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_receipt_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("return_number", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("posted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_purchase_returns_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["purchase_order_id"], ["purchase_orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["goods_receipt_id"], ["goods_receipts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["posted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("company_id", "return_number", name="uq_purchase_returns_company_number"),
        sa.CheckConstraint("status IN ('DRAFT', 'POSTED', 'CANCELLED')", name="ck_purchase_returns_status"),
    )
    op.create_index("ix_purchase_returns_company_id", "purchase_returns", ["company_id"])
    op.create_index("ix_purchase_returns_company_status", "purchase_returns", ["company_id", "status", "created_at"])
    op.create_index("ix_purchase_returns_company_grn", "purchase_returns", ["company_id", "goods_receipt_id"])

    op.create_table(
        "purchase_return_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("purchase_return_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_receipt_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price_snapshot", sa.Numeric(18, 6), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["purchase_return_id"], ["purchase_returns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["goods_receipt_line_id"], ["goods_receipt_lines.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("purchase_return_id", "goods_receipt_line_id", name="uq_purchase_return_lines_ret_grn_line"),
        sa.UniqueConstraint("ledger_entry_id"),
        sa.CheckConstraint("quantity > 0", name="ck_purchase_return_lines_qty_pos"),
    )
    op.create_index("ix_purchase_return_lines_purchase_return_id", "purchase_return_lines", ["purchase_return_id"])
    op.create_index("ix_purchase_return_lines_grn_line", "purchase_return_lines", ["goods_receipt_line_id"])

    op.create_table(
        "sales_returns",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sales_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_issue_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("return_number", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("posted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_sales_returns_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sales_order_id"], ["sales_orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["goods_issue_id"], ["goods_issues.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["posted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("company_id", "return_number", name="uq_sales_returns_company_number"),
        sa.CheckConstraint("status IN ('DRAFT', 'POSTED', 'CANCELLED')", name="ck_sales_returns_status"),
    )
    op.create_index("ix_sales_returns_company_id", "sales_returns", ["company_id"])
    op.create_index("ix_sales_returns_company_status", "sales_returns", ["company_id", "status", "created_at"])
    op.create_index("ix_sales_returns_company_gi", "sales_returns", ["company_id", "goods_issue_id"])

    op.create_table(
        "sales_return_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("sales_return_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("goods_issue_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("accepted_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("rejected_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price_snapshot", sa.Numeric(18, 6), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["sales_return_id"], ["sales_returns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["goods_issue_line_id"], ["goods_issue_lines.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("sales_return_id", "goods_issue_line_id", name="uq_sales_return_lines_ret_gi_line"),
        sa.UniqueConstraint("ledger_entry_id"),
        sa.CheckConstraint("accepted_qty >= 0", name="ck_sales_return_lines_acc_non_neg"),
        sa.CheckConstraint("rejected_qty >= 0", name="ck_sales_return_lines_rej_non_neg"),
        sa.CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_sales_return_lines_total_pos"),
    )
    op.create_index("ix_sales_return_lines_sales_return_id", "sales_return_lines", ["sales_return_id"])
    op.create_index("ix_sales_return_lines_gi_line", "sales_return_lines", ["goods_issue_line_id"])


def downgrade() -> None:
    op.drop_index("ix_sales_return_lines_gi_line", table_name="sales_return_lines")
    op.drop_index("ix_sales_return_lines_sales_return_id", table_name="sales_return_lines")
    op.drop_table("sales_return_lines")
    op.drop_index("ix_sales_returns_company_gi", table_name="sales_returns")
    op.drop_index("ix_sales_returns_company_status", table_name="sales_returns")
    op.drop_index("ix_sales_returns_company_id", table_name="sales_returns")
    op.drop_table("sales_returns")
    op.drop_index("ix_purchase_return_lines_grn_line", table_name="purchase_return_lines")
    op.drop_index("ix_purchase_return_lines_purchase_return_id", table_name="purchase_return_lines")
    op.drop_table("purchase_return_lines")
    op.drop_index("ix_purchase_returns_company_grn", table_name="purchase_returns")
    op.drop_index("ix_purchase_returns_company_status", table_name="purchase_returns")
    op.drop_index("ix_purchase_returns_company_id", table_name="purchase_returns")
    op.drop_table("purchase_returns")
