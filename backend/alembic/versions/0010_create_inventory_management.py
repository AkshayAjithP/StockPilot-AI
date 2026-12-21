"""Create inventory management tables and immutability trigger

Revision ID: 0010_create_inventory_management
Revises: 0009_superadmin_nullable_company
Create Date: 2026-12-20 17:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0010_create_inventory_management"
down_revision: str | None = "0009_superadmin_nullable_company"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_MOVEMENT_TYPES_SQL = (
    "'OPENING_STOCK', 'ADJUSTMENT_IN', 'ADJUSTMENT_OUT', 'PURCHASE_RECEIPT', "
    "'TRANSFER_OUT', 'TRANSFER_IN', 'SALES_ISSUE', 'SALES_RETURN', "
    "'PURCHASE_RETURN', 'ADJUSTMENT_REVERSAL'"
)
_ADJUSTMENT_TYPES_SQL = "'OPENING_STOCK', 'ADJUSTMENT'"
_ADJUSTMENT_STATUSES_SQL = "'DRAFT', 'POSTED', 'CANCELLED'"
_ADJUSTMENT_REASON_CODES_SQL = (
    "'CYCLE_COUNT', 'DAMAGED', 'EXPIRED', 'FOUND', 'THEFT_LOSS', "
    "'DATA_CORRECTION', 'REVERSAL'"
)


def upgrade() -> None:
    # 1. Add composite (company_id, id) unique constraints so inventory tables
    #    can enforce same-company integrity via composite foreign keys.
    op.create_unique_constraint("uq_warehouses_company_id", "warehouses", ["company_id", "id"])
    op.create_unique_constraint("uq_products_company_id", "products", ["company_id", "id"])
    op.create_unique_constraint("uq_categories_company_id", "categories", ["company_id", "id"])

    # 2. inventory_balances
    op.create_table(
        "inventory_balances",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "on_hand_qty",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "reserved_qty",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "incoming_qty",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "low_stock_threshold",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "available_qty",
            sa.Numeric(precision=18, scale=4),
            sa.Computed("on_hand_qty - reserved_qty", persisted=True),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_inventory_balances_company_warehouse",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_inventory_balances_company_product",
        ),
        sa.UniqueConstraint(
            "company_id",
            "warehouse_id",
            "product_id",
            name="uq_inventory_balances_company_wh_product",
        ),
        sa.CheckConstraint("on_hand_qty >= 0", name="ck_inventory_balances_on_hand_non_negative"),
        sa.CheckConstraint("reserved_qty >= 0", name="ck_inventory_balances_reserved_non_negative"),
        sa.CheckConstraint("incoming_qty >= 0", name="ck_inventory_balances_incoming_non_negative"),
        sa.CheckConstraint(
            "low_stock_threshold >= 0",
            name="ck_inventory_balances_threshold_non_negative",
        ),
        sa.CheckConstraint(
            "reserved_qty <= on_hand_qty",
            name="ck_inventory_balances_reserved_lte_on_hand",
        ),
    )
    op.create_index(
        op.f("ix_inventory_balances_company_id"),
        "inventory_balances",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_balances_company_warehouse",
        "inventory_balances",
        ["company_id", "warehouse_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_balances_company_product",
        "inventory_balances",
        ["company_id", "product_id"],
        unique=False,
    )

    # 3. stock_ledger
    op.create_table(
        "stock_ledger",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("movement_type", sa.String(length=40), nullable=False),
        sa.Column("quantity_delta", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("previous_on_hand", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("new_on_hand", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column(
            "previous_reserved",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "new_reserved",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("reference_type", sa.String(length=50), nullable=False),
        sa.Column("reference_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("transaction_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reversed_entry_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_ledger_company_warehouse",
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_ledger_company_product",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reversed_entry_id"], ["stock_ledger.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            f"movement_type IN ({_MOVEMENT_TYPES_SQL})",
            name="ck_stock_ledger_movement_type",
        ),
        sa.CheckConstraint("quantity_delta != 0", name="ck_stock_ledger_quantity_delta_nonzero"),
        sa.CheckConstraint("previous_on_hand >= 0", name="ck_stock_ledger_prev_on_hand_non_neg"),
        sa.CheckConstraint("new_on_hand >= 0", name="ck_stock_ledger_new_on_hand_non_neg"),
        sa.CheckConstraint("previous_reserved >= 0", name="ck_stock_ledger_prev_reserved_non_neg"),
        sa.CheckConstraint("new_reserved >= 0", name="ck_stock_ledger_new_reserved_non_neg"),
    )
    op.create_index(op.f("ix_stock_ledger_company_id"), "stock_ledger", ["company_id"], unique=False)
    op.create_index(
        op.f("ix_stock_ledger_created_by_id"), "stock_ledger", ["created_by_id"], unique=False
    )
    op.create_index(
        "ix_stock_ledger_company_wh_product_created",
        "stock_ledger",
        ["company_id", "warehouse_id", "product_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_stock_ledger_company_warehouse",
        "stock_ledger",
        ["company_id", "warehouse_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_ledger_company_product",
        "stock_ledger",
        ["company_id", "product_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_ledger_company_movement_date",
        "stock_ledger",
        ["company_id", "movement_type", "transaction_date"],
        unique=False,
    )
    op.create_index(
        "ix_stock_ledger_company_reference",
        "stock_ledger",
        ["company_id", "reference_type", "reference_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_ledger_company_txn_date",
        "stock_ledger",
        ["company_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        "uq_stock_ledger_company_idempotency_key",
        "stock_ledger",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_stock_ledger_reversed_entry_id",
        "stock_ledger",
        ["reversed_entry_id"],
        unique=True,
        postgresql_where=sa.text("reversed_entry_id IS NOT NULL"),
        sqlite_where=sa.text("reversed_entry_id IS NOT NULL"),
    )

    # 4. stock_adjustments
    op.create_table(
        "stock_adjustments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("adjustment_number", sa.String(length=64), nullable=False),
        sa.Column("adjustment_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="POSTED"),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("transaction_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("posted_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("reversal_of_adjustment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_adjustments_company_warehouse",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["posted_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["reversal_of_adjustment_id"], ["stock_adjustments.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "company_id",
            "adjustment_number",
            name="uq_stock_adjustments_company_number",
        ),
        sa.CheckConstraint(
            f"adjustment_type IN ({_ADJUSTMENT_TYPES_SQL})",
            name="ck_stock_adjustments_type",
        ),
        sa.CheckConstraint(
            f"status IN ({_ADJUSTMENT_STATUSES_SQL})",
            name="ck_stock_adjustments_status",
        ),
        sa.CheckConstraint(
            f"reason_code IS NULL OR reason_code IN ({_ADJUSTMENT_REASON_CODES_SQL})",
            name="ck_stock_adjustments_reason_code",
        ),
    )
    op.create_index(
        op.f("ix_stock_adjustments_company_id"),
        "stock_adjustments",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_adjustments_created_by_id"),
        "stock_adjustments",
        ["created_by_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_adjustments_company_warehouse",
        "stock_adjustments",
        ["company_id", "warehouse_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_adjustments_company_type_status",
        "stock_adjustments",
        ["company_id", "adjustment_type", "status"],
        unique=False,
    )
    op.create_index(
        "ix_stock_adjustments_company_txn_date",
        "stock_adjustments",
        ["company_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        "uq_stock_adjustments_company_idempotency_key",
        "stock_adjustments",
        ["company_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_stock_adjustments_reversal_of_id",
        "stock_adjustments",
        ["reversal_of_adjustment_id"],
        unique=True,
        postgresql_where=sa.text("reversal_of_adjustment_id IS NOT NULL"),
        sqlite_where=sa.text("reversal_of_adjustment_id IS NOT NULL"),
    )

    # 5. stock_adjustment_lines
    op.create_table(
        "stock_adjustment_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("adjustment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quantity_delta", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["adjustment_id"], ["stock_adjustments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_adjustment_lines_company_product",
        ),
        sa.UniqueConstraint(
            "adjustment_id",
            "product_id",
            name="uq_stock_adjustment_lines_adjustment_product",
        ),
        sa.CheckConstraint("quantity_delta != 0", name="ck_stock_adjustment_lines_qty_nonzero"),
    )
    op.create_index(
        op.f("ix_stock_adjustment_lines_adjustment_id"),
        "stock_adjustment_lines",
        ["adjustment_id"],
        unique=False,
    )
    op.create_index(
        "ix_stock_adjustment_lines_company_product",
        "stock_adjustment_lines",
        ["company_id", "product_id"],
        unique=False,
    )

    # 6. PostgreSQL immutability trigger on stock_ledger
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_stock_ledger_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'stock_ledger is immutable: % operations are not allowed', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_stock_ledger_immutable
            BEFORE UPDATE OR DELETE ON stock_ledger
            FOR EACH ROW
            EXECUTE FUNCTION prevent_stock_ledger_mutation();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_stock_ledger_immutable ON stock_ledger;")
        op.execute("DROP FUNCTION IF EXISTS prevent_stock_ledger_mutation();")

    op.drop_index(
        "ix_stock_adjustment_lines_company_product",
        table_name="stock_adjustment_lines",
    )
    op.drop_index(
        op.f("ix_stock_adjustment_lines_adjustment_id"),
        table_name="stock_adjustment_lines",
    )
    op.drop_table("stock_adjustment_lines")

    op.drop_index("uq_stock_adjustments_reversal_of_id", table_name="stock_adjustments")
    op.drop_index(
        "uq_stock_adjustments_company_idempotency_key", table_name="stock_adjustments"
    )
    op.drop_index("ix_stock_adjustments_company_txn_date", table_name="stock_adjustments")
    op.drop_index("ix_stock_adjustments_company_type_status", table_name="stock_adjustments")
    op.drop_index("ix_stock_adjustments_company_warehouse", table_name="stock_adjustments")
    op.drop_index(op.f("ix_stock_adjustments_created_by_id"), table_name="stock_adjustments")
    op.drop_index(op.f("ix_stock_adjustments_company_id"), table_name="stock_adjustments")
    op.drop_table("stock_adjustments")

    op.drop_index("uq_stock_ledger_reversed_entry_id", table_name="stock_ledger")
    op.drop_index("uq_stock_ledger_company_idempotency_key", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_txn_date", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_reference", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_movement_date", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_product", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_warehouse", table_name="stock_ledger")
    op.drop_index("ix_stock_ledger_company_wh_product_created", table_name="stock_ledger")
    op.drop_index(op.f("ix_stock_ledger_created_by_id"), table_name="stock_ledger")
    op.drop_index(op.f("ix_stock_ledger_company_id"), table_name="stock_ledger")
    op.drop_table("stock_ledger")

    op.drop_index("ix_inventory_balances_company_product", table_name="inventory_balances")
    op.drop_index("ix_inventory_balances_company_warehouse", table_name="inventory_balances")
    op.drop_index(op.f("ix_inventory_balances_company_id"), table_name="inventory_balances")
    op.drop_table("inventory_balances")

    op.drop_constraint("uq_categories_company_id", "categories", type_="unique")
    op.drop_constraint("uq_products_company_id", "products", type_="unique")
    op.drop_constraint("uq_warehouses_company_id", "warehouses", type_="unique")
