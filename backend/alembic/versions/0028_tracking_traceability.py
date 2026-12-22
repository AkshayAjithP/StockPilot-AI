"""Add nullable batch/serial/bin traceability columns and IN_TRANSIT serial status (G-20/G-21).

Revision ID: 0028_tracking_traceability
Revises: 0027_advanced_inventory
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa

revision = "0028_tracking_traceability"
down_revision = "0027_advanced_inventory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Extend serial status check constraint to allow IN_TRANSIT for two-step transfers
    op.drop_constraint("ck_inv_serials_status_valid", "inventory_serials", type_="check")
    op.create_check_constraint(
        "ck_inv_serials_status_valid",
        "inventory_serials",
        "status IN ('AVAILABLE', 'RESERVED', 'IN_TRANSIT', 'ISSUED', 'RETURNED', 'DAMAGED')",
    )

    # 2. Goods receipt line traceability
    op.add_column("goods_receipt_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("goods_receipt_lines", sa.Column("manufacturing_date", sa.Date(), nullable=True))
    op.add_column("goods_receipt_lines", sa.Column("expiry_date", sa.Date(), nullable=True))
    op.add_column("goods_receipt_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("goods_receipt_lines", sa.Column("bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_gr_lines_bin_id", "goods_receipt_lines", "warehouse_bins", ["bin_id"], ["id"], ondelete="SET NULL"
    )

    # 3. Goods issue line traceability
    op.add_column("goods_issue_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("goods_issue_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("goods_issue_lines", sa.Column("bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_gi_lines_bin_id", "goods_issue_lines", "warehouse_bins", ["bin_id"], ["id"], ondelete="SET NULL"
    )

    # 4. Stock transfer dispatch line traceability
    op.add_column("stock_transfer_dispatch_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("stock_transfer_dispatch_lines", sa.Column("manufacturing_date", sa.Date(), nullable=True))
    op.add_column("stock_transfer_dispatch_lines", sa.Column("expiry_date", sa.Date(), nullable=True))
    op.add_column("stock_transfer_dispatch_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("stock_transfer_dispatch_lines", sa.Column("source_bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_st_dispatch_lines_src_bin_id",
        "stock_transfer_dispatch_lines",
        "warehouse_bins",
        ["source_bin_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 5. Stock transfer receipt line traceability
    op.add_column("stock_transfer_receipt_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("stock_transfer_receipt_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("stock_transfer_receipt_lines", sa.Column("destination_bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_st_receipt_lines_dst_bin_id",
        "stock_transfer_receipt_lines",
        "warehouse_bins",
        ["destination_bin_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 6. Purchase return line traceability
    op.add_column("purchase_return_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("purchase_return_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("purchase_return_lines", sa.Column("bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_pr_lines_bin_id", "purchase_return_lines", "warehouse_bins", ["bin_id"], ["id"], ondelete="SET NULL"
    )

    # 7. Sales return line traceability
    op.add_column("sales_return_lines", sa.Column("batch_number", sa.String(length=80), nullable=True))
    op.add_column("sales_return_lines", sa.Column("serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("sales_return_lines", sa.Column("damaged_serial_numbers_json", sa.Text(), nullable=True))
    op.add_column("sales_return_lines", sa.Column("bin_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_sr_lines_bin_id", "sales_return_lines", "warehouse_bins", ["bin_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_sr_lines_bin_id", "sales_return_lines", type_="foreignkey")
    op.drop_column("sales_return_lines", "bin_id")
    op.drop_column("sales_return_lines", "damaged_serial_numbers_json")
    op.drop_column("sales_return_lines", "serial_numbers_json")
    op.drop_column("sales_return_lines", "batch_number")

    op.drop_constraint("fk_pr_lines_bin_id", "purchase_return_lines", type_="foreignkey")
    op.drop_column("purchase_return_lines", "bin_id")
    op.drop_column("purchase_return_lines", "serial_numbers_json")
    op.drop_column("purchase_return_lines", "batch_number")

    op.drop_constraint("fk_st_receipt_lines_dst_bin_id", "stock_transfer_receipt_lines", type_="foreignkey")
    op.drop_column("stock_transfer_receipt_lines", "destination_bin_id")
    op.drop_column("stock_transfer_receipt_lines", "serial_numbers_json")
    op.drop_column("stock_transfer_receipt_lines", "batch_number")

    op.drop_constraint("fk_st_dispatch_lines_src_bin_id", "stock_transfer_dispatch_lines", type_="foreignkey")
    op.drop_column("stock_transfer_dispatch_lines", "source_bin_id")
    op.drop_column("stock_transfer_dispatch_lines", "serial_numbers_json")
    op.drop_column("stock_transfer_dispatch_lines", "expiry_date")
    op.drop_column("stock_transfer_dispatch_lines", "manufacturing_date")
    op.drop_column("stock_transfer_dispatch_lines", "batch_number")

    op.drop_constraint("fk_gi_lines_bin_id", "goods_issue_lines", type_="foreignkey")
    op.drop_column("goods_issue_lines", "bin_id")
    op.drop_column("goods_issue_lines", "serial_numbers_json")
    op.drop_column("goods_issue_lines", "batch_number")

    op.drop_constraint("fk_gr_lines_bin_id", "goods_receipt_lines", type_="foreignkey")
    op.drop_column("goods_receipt_lines", "bin_id")
    op.drop_column("goods_receipt_lines", "serial_numbers_json")
    op.drop_column("goods_receipt_lines", "expiry_date")
    op.drop_column("goods_receipt_lines", "manufacturing_date")
    op.drop_column("goods_receipt_lines", "batch_number")

    op.drop_constraint("ck_inv_serials_status_valid", "inventory_serials", type_="check")
    op.create_check_constraint(
        "ck_inv_serials_status_valid",
        "inventory_serials",
        "status IN ('AVAILABLE', 'RESERVED', 'ISSUED', 'RETURNED', 'DAMAGED')",
    )
