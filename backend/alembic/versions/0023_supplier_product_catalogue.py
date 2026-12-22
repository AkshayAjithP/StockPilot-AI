"""Create supplier_products table for G-16 Supplier-Product Catalogue.

Revision ID: 0023_supplier_product_catalogue
Revises: 0022_cycle_counting
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_supplier_product_catalogue"
down_revision: str | None = "0022_cycle_counting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "supplier_products",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_sku", sa.String(length=100), nullable=True),
        sa.Column("supplier_description", sa.Text(), nullable=True),
        sa.Column("unit_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("min_order_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        sa.Column("is_preferred", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "supplier_id"],
            ["suppliers.company_id", "suppliers.id"],
            ondelete="RESTRICT",
            name="fk_supplier_products_company_supplier",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_supplier_products_company_product",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "company_id",
            "supplier_id",
            "product_id",
            name="uq_supplier_products_company_supplier_product",
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_supplier_products_price_non_neg"),
        sa.CheckConstraint(
            "min_order_qty IS NULL OR min_order_qty > 0",
            name="ck_supplier_products_moq_positive",
        ),
        sa.CheckConstraint(
            "lead_time_days IS NULL OR lead_time_days >= 0",
            name="ck_supplier_products_lead_non_neg",
        ),
        sa.CheckConstraint(
            "NOT (is_preferred AND NOT is_active)",
            name="ck_supplier_products_preferred_active",
        ),
    )
    op.create_index("ix_supplier_products_company_id", "supplier_products", ["company_id"])
    op.create_index(
        "ix_supplier_products_company_supplier",
        "supplier_products",
        ["company_id", "supplier_id"],
    )
    op.create_index(
        "ix_supplier_products_company_product",
        "supplier_products",
        ["company_id", "product_id"],
    )
    op.create_index(
        "uq_supplier_products_preferred_per_product",
        "supplier_products",
        ["company_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("is_preferred = true"),
        sqlite_where=sa.text("is_preferred = 1"),
    )
    op.create_index(
        "uq_supplier_products_company_supplier_sku",
        "supplier_products",
        ["company_id", "supplier_id", "supplier_sku"],
        unique=True,
        postgresql_where=sa.text("supplier_sku IS NOT NULL"),
        sqlite_where=sa.text("supplier_sku IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_supplier_products_company_supplier_sku", table_name="supplier_products")
    op.drop_index("uq_supplier_products_preferred_per_product", table_name="supplier_products")
    op.drop_index("ix_supplier_products_company_product", table_name="supplier_products")
    op.drop_index("ix_supplier_products_company_supplier", table_name="supplier_products")
    op.drop_index("ix_supplier_products_company_id", table_name="supplier_products")
    op.drop_table("supplier_products")
