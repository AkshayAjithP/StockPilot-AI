import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


RETURN_STATUSES: tuple[str, ...] = ("DRAFT", "POSTED", "CANCELLED")


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class PurchaseReturn(Base):
    """Partial or full return of previously accepted GRN goods back to a supplier (G-09)."""

    __tablename__ = "purchase_returns"
    __table_args__ = (
        UniqueConstraint("company_id", "return_number", name="uq_purchase_returns_company_number"),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_purchase_returns_company_warehouse",
        ),
        CheckConstraint(f"status IN ({_sql_in(RETURN_STATUSES)})", name="ck_purchase_returns_status"),
        Index("ix_purchase_returns_company_status", "company_id", "status", "created_at"),
        Index("ix_purchase_returns_company_grn", "company_id", "goods_receipt_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False)
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("goods_receipts.id", ondelete="RESTRICT"), nullable=False)
    return_number: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    posted_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now)

    warehouse: Mapped["Warehouse"] = relationship("Warehouse", foreign_keys=[warehouse_id], primaryjoin="PurchaseReturn.warehouse_id == Warehouse.id", viewonly=True)
    supplier: Mapped["Supplier"] = relationship("Supplier", foreign_keys=[supplier_id])
    goods_receipt: Mapped["GoodsReceipt"] = relationship("GoodsReceipt", foreign_keys=[goods_receipt_id])
    purchase_order: Mapped["PurchaseOrder"] = relationship("PurchaseOrder", foreign_keys=[purchase_order_id])
    created_by: Mapped["User"] = relationship("User", foreign_keys=[created_by_id])
    posted_by: Mapped["User | None"] = relationship("User", foreign_keys=[posted_by_id])
    lines: Mapped[list["PurchaseReturnLine"]] = relationship("PurchaseReturnLine", back_populates="purchase_return", cascade="all, delete-orphan")


class PurchaseReturnLine(Base):
    __tablename__ = "purchase_return_lines"
    __table_args__ = (
        UniqueConstraint("purchase_return_id", "goods_receipt_line_id", name="uq_purchase_return_lines_ret_grn_line"),
        CheckConstraint("quantity > 0", name="ck_purchase_return_lines_qty_pos"),
        Index("ix_purchase_return_lines_grn_line", "goods_receipt_line_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_return_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    goods_receipt_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("goods_receipt_lines.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True, unique=True)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    purchase_return: Mapped["PurchaseReturn"] = relationship("PurchaseReturn", back_populates="lines")
    product: Mapped["Product"] = relationship("Product", foreign_keys=[product_id])


class SalesReturn(Base):
    """Partial or full return of previously issued GI goods back from a customer (G-09)."""

    __tablename__ = "sales_returns"
    __table_args__ = (
        UniqueConstraint("company_id", "return_number", name="uq_sales_returns_company_number"),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_sales_returns_company_warehouse",
        ),
        CheckConstraint(f"status IN ({_sql_in(RETURN_STATUSES)})", name="ck_sales_returns_status"),
        Index("ix_sales_returns_company_status", "company_id", "status", "created_at"),
        Index("ix_sales_returns_company_gi", "company_id", "goods_issue_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    goods_issue_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("goods_issues.id", ondelete="RESTRICT"), nullable=False)
    return_number: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    posted_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now)

    warehouse: Mapped["Warehouse"] = relationship("Warehouse", foreign_keys=[warehouse_id], primaryjoin="SalesReturn.warehouse_id == Warehouse.id", viewonly=True)
    customer: Mapped["Customer"] = relationship("Customer", foreign_keys=[customer_id])
    goods_issue: Mapped["GoodsIssue"] = relationship("GoodsIssue", foreign_keys=[goods_issue_id])
    sales_order: Mapped["SalesOrder"] = relationship("SalesOrder", foreign_keys=[sales_order_id])
    created_by: Mapped["User"] = relationship("User", foreign_keys=[created_by_id])
    posted_by: Mapped["User | None"] = relationship("User", foreign_keys=[posted_by_id])
    lines: Mapped[list["SalesReturnLine"]] = relationship("SalesReturnLine", back_populates="sales_return", cascade="all, delete-orphan")


class SalesReturnLine(Base):
    __tablename__ = "sales_return_lines"
    __table_args__ = (
        UniqueConstraint("sales_return_id", "goods_issue_line_id", name="uq_sales_return_lines_ret_gi_line"),
        CheckConstraint("accepted_qty >= 0", name="ck_sales_return_lines_acc_non_neg"),
        CheckConstraint("rejected_qty >= 0", name="ck_sales_return_lines_rej_non_neg"),
        CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_sales_return_lines_total_pos"),
        Index("ix_sales_return_lines_gi_line", "goods_issue_line_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sales_return_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sales_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    goods_issue_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("goods_issue_lines.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    accepted_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    rejected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unit_price_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True, unique=True)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    damaged_serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    sales_return: Mapped["SalesReturn"] = relationship("SalesReturn", back_populates="lines")
    product: Mapped["Product"] = relationship("Product", foreign_keys=[product_id])
