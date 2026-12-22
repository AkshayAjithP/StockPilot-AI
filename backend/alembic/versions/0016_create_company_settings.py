"""Create company_settings table for G-03 Company & System Settings.

Revision ID: 0016_create_company_settings
Revises: 0015_login_throttle_buckets
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_create_company_settings"
down_revision: str | None = "0015_login_throttle_buckets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_settings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "base_currency",
            sa.String(length=3),
            nullable=False,
            server_default=sa.text("'INR'"),
        ),
        sa.Column(
            "timezone",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'UTC'"),
        ),
        sa.Column(
            "fiscal_year_start_month",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("4"),
        ),
        sa.Column("default_warehouse_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "negative_stock_policy",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'BLOCK'"),
        ),
        sa.Column(
            "purchase_order_prefix",
            sa.String(length=10),
            nullable=False,
            server_default=sa.text("'PO'"),
        ),
        sa.Column(
            "sales_order_prefix",
            sa.String(length=10),
            nullable=False,
            server_default=sa.text("'SO'"),
        ),
        sa.Column(
            "stock_transfer_prefix",
            sa.String(length=10),
            nullable=False,
            server_default=sa.text("'TR'"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["company_id", "default_warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_company_settings_company_default_warehouse",
        ),
        sa.UniqueConstraint("company_id", name="uq_company_settings_company_id"),
        sa.CheckConstraint(
            "fiscal_year_start_month >= 1 AND fiscal_year_start_month <= 12",
            name="ck_company_settings_fiscal_month_valid",
        ),
        sa.CheckConstraint(
            "negative_stock_policy IN ('BLOCK')",
            name="ck_company_settings_negative_stock_policy",
        ),
    )
    op.create_index(
        "ix_company_settings_company_id",
        "company_settings",
        ["company_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_company_settings_company_id", table_name="company_settings")
    op.drop_table("company_settings")
