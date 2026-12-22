"""Create inventory_cost_balances and inventory_valuation_movements tables for G-06.

Revision ID: 0025_inventory_valuation
Revises: 0024_returns
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_inventory_valuation"
down_revision: str | None = "0024_returns"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inventory_cost_balances",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("average_unit_cost", sa.Numeric(18, 6), nullable=True),
        sa.Column("total_value", sa.Numeric(18, 6), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("is_valued", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_inv_cost_balances_company_wh",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_inv_cost_balances_company_prod",
        ),
        sa.UniqueConstraint(
            "company_id",
            "warehouse_id",
            "product_id",
            name="uq_inv_cost_balances_company_wh_prod",
        ),
        sa.CheckConstraint(
            "average_unit_cost IS NULL OR average_unit_cost >= 0",
            name="ck_inv_cost_balances_avg_non_neg",
        ),
    )
    op.create_index("ix_inv_cost_balances_company_id", "inventory_cost_balances", ["company_id"])
    op.create_index("ix_inv_cost_balances_company_wh", "inventory_cost_balances", ["company_id", "warehouse_id"])

    op.create_table(
        "inventory_valuation_movements",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("stock_ledger_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("movement_type", sa.String(length=40), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("total_value", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("source_reference", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["stock_ledger_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("stock_ledger_entry_id"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_inv_val_mov_unit_cost_non_neg"),
    )
    op.create_index("ix_inv_val_mov_company_id", "inventory_valuation_movements", ["company_id"])
    op.create_index("ix_inv_val_mov_company_created", "inventory_valuation_movements", ["company_id", "created_at"])
    op.create_index("ix_inv_val_mov_company_wh_prod", "inventory_valuation_movements", ["company_id", "warehouse_id", "product_id"])
    op.create_index(
        "uq_inv_val_mov_company_idem",
        "inventory_valuation_movements",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_inv_val_mov_company_idem", table_name="inventory_valuation_movements")
    op.drop_index("ix_inv_val_mov_company_wh_prod", table_name="inventory_valuation_movements")
    op.drop_index("ix_inv_val_mov_company_created", table_name="inventory_valuation_movements")
    op.drop_index("ix_inv_val_mov_company_id", table_name="inventory_valuation_movements")
    op.drop_table("inventory_valuation_movements")
    op.drop_index("ix_inv_cost_balances_company_wh", table_name="inventory_cost_balances")
    op.drop_index("ix_inv_cost_balances_company_id", table_name="inventory_cost_balances")
    op.drop_table("inventory_cost_balances")
