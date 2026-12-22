"""Phase 3B advanced inventory: hierarchical categories (G-19), batch/serial/expiry (G-20), warehouse zones/bins (G-21).

Revision ID: 0027_advanced_inventory
Revises: 0026_notifications
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa

revision = "0027_advanced_inventory"
down_revision = "0026_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # G-19: Hierarchical categories
    op.add_column("categories", sa.Column("parent_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_categories_parent_id",
        "categories",
        "categories",
        ["parent_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])
    op.create_check_constraint(
        "ck_categories_no_self_parent",
        "categories",
        "parent_id IS NULL OR parent_id <> id",
    )

    # G-20: Optional tracking flags on products + batches + serials
    op.add_column(
        "products",
        sa.Column("track_batches", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "products",
        sa.Column("track_serials", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "products",
        sa.Column("track_expiry", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    op.create_table(
        "inventory_batches",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_number", sa.String(length=80), nullable=False),
        sa.Column("manufacturing_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("quantity_on_hand", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ACTIVE"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "warehouse_id", "product_id", "batch_number", name="uq_inv_batches_company_wh_prod_num"),
        sa.CheckConstraint("quantity_on_hand >= 0", name="ck_inv_batches_qty_non_neg"),
        sa.CheckConstraint("status IN ('ACTIVE', 'QUARANTINE', 'EXPIRED', 'DEPLETED')", name="ck_inv_batches_status_valid"),
    )
    op.create_index("ix_inv_batches_company_id", "inventory_batches", ["company_id"])
    op.create_index("ix_inv_batches_company_expiry", "inventory_batches", ["company_id", "expiry_date"])
    op.create_index("ix_inv_batches_company_wh_prod", "inventory_batches", ["company_id", "warehouse_id", "product_id"])

    op.create_table(
        "inventory_serials",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("serial_number", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="AVAILABLE"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "product_id", "serial_number", name="uq_inv_serials_company_prod_serial"),
        sa.CheckConstraint("status IN ('AVAILABLE', 'RESERVED', 'ISSUED', 'RETURNED', 'DAMAGED')", name="ck_inv_serials_status_valid"),
    )
    op.create_index("ix_inv_serials_company_id", "inventory_serials", ["company_id"])
    op.create_index("ix_inv_serials_company_wh_prod", "inventory_serials", ["company_id", "warehouse_id", "product_id"])

    # G-21: Warehouse zones, bins, and bin stock allocations
    op.create_table(
        "warehouse_zones",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "warehouse_id", "code", name="uq_wh_zones_company_wh_code"),
    )
    op.create_index("ix_wh_zones_company_id", "warehouse_zones", ["company_id"])
    op.create_index("ix_wh_zones_company_wh", "warehouse_zones", ["company_id", "warehouse_id"])

    op.create_table(
        "warehouse_bins",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("zone_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouse_zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("bin_type", sa.String(length=30), nullable=False, server_default="STORAGE"),
        sa.Column("max_capacity", sa.Numeric(18, 4), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "warehouse_id", "code", name="uq_wh_bins_company_wh_code"),
    )
    op.create_index("ix_wh_bins_company_id", "warehouse_bins", ["company_id"])
    op.create_index("ix_wh_bins_company_wh", "warehouse_bins", ["company_id", "warehouse_id"])

    op.create_table(
        "bin_stock_allocations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bin_id", sa.Uuid(as_uuid=True), sa.ForeignKey("warehouse_bins.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "bin_id", "product_id", name="uq_bin_stock_company_bin_prod"),
        sa.CheckConstraint("quantity >= 0", name="ck_bin_stock_qty_non_neg"),
    )
    op.create_index("ix_bin_stock_company_id", "bin_stock_allocations", ["company_id"])
    op.create_index("ix_bin_stock_company_wh_prod", "bin_stock_allocations", ["company_id", "warehouse_id", "product_id"])


def downgrade() -> None:
    op.drop_index("ix_bin_stock_company_wh_prod", table_name="bin_stock_allocations")
    op.drop_index("ix_bin_stock_company_id", table_name="bin_stock_allocations")
    op.drop_table("bin_stock_allocations")

    op.drop_index("ix_wh_bins_company_wh", table_name="warehouse_bins")
    op.drop_index("ix_wh_bins_company_id", table_name="warehouse_bins")
    op.drop_table("warehouse_bins")

    op.drop_index("ix_wh_zones_company_wh", table_name="warehouse_zones")
    op.drop_index("ix_wh_zones_company_id", table_name="warehouse_zones")
    op.drop_table("warehouse_zones")

    op.drop_index("ix_inv_serials_company_wh_prod", table_name="inventory_serials")
    op.drop_index("ix_inv_serials_company_id", table_name="inventory_serials")
    op.drop_table("inventory_serials")

    op.drop_index("ix_inv_batches_company_wh_prod", table_name="inventory_batches")
    op.drop_index("ix_inv_batches_company_expiry", table_name="inventory_batches")
    op.drop_index("ix_inv_batches_company_id", table_name="inventory_batches")
    op.drop_table("inventory_batches")

    op.drop_column("products", "track_expiry")
    op.drop_column("products", "track_serials")
    op.drop_column("products", "track_batches")

    op.drop_constraint("ck_categories_no_self_parent", "categories", type_="check")
    op.drop_index("ix_categories_parent_id", table_name="categories")
    op.drop_constraint("fk_categories_parent_id", "categories", type_="foreignkey")
    op.drop_column("categories", "parent_id")
