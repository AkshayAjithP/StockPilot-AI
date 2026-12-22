import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


PO_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_RECEIVED",
    "FULLY_RECEIVED",
    "CANCELLED",
)

PO_DISCOUNT_TYPES: tuple[str, ...] = (
    "NONE",
    "PERCENT",
    "AMOUNT",
)

GOODS_RECEIPT_STATUSES: tuple[str, ...] = (
    "POSTED",
    "REVERSED",
)

PO_HISTORY_ACTIONS: tuple[str, ...] = (
    "CREATED",
    "UPDATED",
    "SUBMITTED",
    "APPROVED",
    "CANCELLED",
    "RECEIPT_POSTED",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class PurchaseOrderSequence(Base):
    """Per-company database-backed sequence for concurrent PO and GRN numbering."""

    __tablename__ = "purchase_order_sequences"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    po_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    grn_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class PurchaseOrder(Base):
    """Company-scoped Purchase Order header with strict lifecycle and approval tracking."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "po_number", name="uq_purchase_orders_company_po_number"),
        UniqueConstraint("company_id", "id", name="uq_purchase_orders_company_id"),
        ForeignKeyConstraint(
            ["company_id", "supplier_id"],
            ["suppliers.company_id", "suppliers.id"],
            ondelete="RESTRICT",
            name="fk_purchase_orders_company_supplier",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_purchase_orders_company_warehouse",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(PO_STATUSES)})",
            name="ck_purchase_orders_status_valid",
        ),
        CheckConstraint("subtotal_amount >= 0", name="ck_purchase_orders_subtotal_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_purchase_orders_discount_non_negative"),
        CheckConstraint("tax_amount >= 0", name="ck_purchase_orders_tax_non_negative"),
        CheckConstraint("grand_total >= 0", name="ck_purchase_orders_grand_total_non_negative"),
        Index("ix_purchase_orders_company_status", "company_id", "status"),
        Index("ix_purchase_orders_company_warehouse", "company_id", "warehouse_id"),
        Index("ix_purchase_orders_company_supplier", "company_id", "supplier_id"),
        Index("ix_purchase_orders_company_po_date", "company_id", "po_date"),
        Index("ix_purchase_orders_company_expected_date", "company_id", "expected_delivery_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    po_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    po_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default="INR")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT", server_default="DRAFT")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    grand_total: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    cancelled_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    supplier = relationship("Supplier", foreign_keys=[supplier_id], primaryjoin="PurchaseOrder.supplier_id == Supplier.id", viewonly=True)
    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id], primaryjoin="PurchaseOrder.warehouse_id == Warehouse.id", viewonly=True)
    company = relationship("Company", foreign_keys=[company_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    submitted_by = relationship("User", foreign_keys=[submitted_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        "PurchaseOrderLine",
        back_populates="purchase_order",
        order_by="PurchaseOrderLine.line_number",
    )
    history: Mapped[list["PurchaseOrderHistory"]] = relationship(
        "PurchaseOrderHistory",
        back_populates="purchase_order",
        order_by="PurchaseOrderHistory.created_at",
    )
    goods_receipts: Mapped[list["GoodsReceipt"]] = relationship(
        "GoodsReceipt",
        back_populates="purchase_order",
        order_by="GoodsReceipt.receipt_date.desc()",
    )


class PurchaseOrderLine(Base):
    """Line item belonging to a Purchase Order."""

    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("purchase_order_id", "line_number", name="uq_po_lines_po_line_number"),
        UniqueConstraint("company_id", "purchase_order_id", "id", name="uq_po_lines_company_po_id"),
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_po_lines_company_po",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_po_lines_company_product",
        ),
        CheckConstraint(
            f"discount_type IN ({_sql_in(PO_DISCOUNT_TYPES)})",
            name="ck_po_lines_discount_type_valid",
        ),
        CheckConstraint("ordered_qty > 0", name="ck_po_lines_ordered_qty_positive"),
        CheckConstraint("unit_price >= 0", name="ck_po_lines_unit_price_non_negative"),
        CheckConstraint("discount_value >= 0", name="ck_po_lines_discount_value_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_po_lines_discount_amount_non_negative"),
        CheckConstraint("tax_percent >= 0 AND tax_percent <= 100", name="ck_po_lines_tax_percent_range"),
        CheckConstraint("line_subtotal >= 0", name="ck_po_lines_subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="ck_po_lines_tax_amount_non_negative"),
        CheckConstraint("line_total >= 0", name="ck_po_lines_total_non_negative"),
        CheckConstraint(
            "received_accepted_qty >= 0",
            name="ck_po_lines_received_accepted_non_negative",
        ),
        CheckConstraint(
            "received_rejected_qty >= 0",
            name="ck_po_lines_received_rejected_non_negative",
        ),
        Index("ix_po_lines_company_product", "company_id", "product_id"),
        Index("ix_po_lines_po_id", "purchase_order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    uom: Mapped[str] = mapped_column(String(50), nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    discount_type: Mapped[str] = mapped_column(
        String(10), nullable=False, default="NONE", server_default="NONE"
    )
    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    tax_percent: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    line_subtotal: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    line_total: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    received_accepted_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    received_rejected_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    purchase_order: Mapped["PurchaseOrder"] = relationship(
        "PurchaseOrder",
        back_populates="lines",
        foreign_keys=[purchase_order_id],
        primaryjoin="PurchaseOrderLine.purchase_order_id == PurchaseOrder.id",
    )
    product = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="PurchaseOrderLine.product_id == Product.id",
        viewonly=True,
    )


class PurchaseOrderHistory(Base):
    """Immutable audit trail of PO status transitions and receiving events."""

    __tablename__ = "purchase_order_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_po_history_company_po",
        ),
        CheckConstraint(
            f"action IN ({_sql_in(PO_HISTORY_ACTIONS)})",
            name="ck_po_history_action_valid",
        ),
        Index("ix_po_history_po_created", "purchase_order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    purchase_order: Mapped["PurchaseOrder"] = relationship(
        "PurchaseOrder",
        back_populates="history",
        foreign_keys=[purchase_order_id],
        primaryjoin="PurchaseOrderHistory.purchase_order_id == PurchaseOrder.id",
    )
    actor = relationship("User", foreign_keys=[actor_id])


class GoodsReceipt(Base):
    """Posted Goods Receipt record linked to an approved Purchase Order."""

    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("company_id", "receipt_number", name="uq_goods_receipts_company_receipt_number"),
        UniqueConstraint("company_id", "purchase_order_id", "id", name="uq_goods_receipts_company_po_id"),
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_company_po",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_company_warehouse",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(GOODS_RECEIPT_STATUSES)})",
            name="ck_goods_receipts_status_valid",
        ),
        Index("ix_goods_receipts_company_po", "company_id", "purchase_order_id"),
        Index("ix_goods_receipts_company_warehouse_date", "company_id", "warehouse_id", "receipt_date"),
        Index(
            "uq_goods_receipts_company_idempotency_key",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    receipt_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    receipt_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSTED", server_default="POSTED")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    over_receive_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    over_receive_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    purchase_order: Mapped["PurchaseOrder"] = relationship(
        "PurchaseOrder",
        back_populates="goods_receipts",
        foreign_keys=[purchase_order_id],
        primaryjoin="GoodsReceipt.purchase_order_id == PurchaseOrder.id",
    )
    warehouse = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="GoodsReceipt.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    received_by = relationship("User", foreign_keys=[received_by_id])
    override_by = relationship("User", foreign_keys=[override_by_id])
    lines: Mapped[list["GoodsReceiptLine"]] = relationship(
        "GoodsReceiptLine",
        back_populates="goods_receipt",
    )


class GoodsReceiptLine(Base):
    """Per-PO-line accepted and rejected quantities inside a Goods Receipt."""

    __tablename__ = "goods_receipt_lines"
    __table_args__ = (
        UniqueConstraint("goods_receipt_id", "purchase_order_line_id", name="uq_gr_lines_receipt_po_line"),
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id", "goods_receipt_id"],
            ["goods_receipts.company_id", "goods_receipts.purchase_order_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_po_receipt",
        ),
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id", "purchase_order_line_id"],
            ["purchase_order_lines.company_id", "purchase_order_lines.purchase_order_id", "purchase_order_lines.id"],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_po_line",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_gr_lines_company_product",
        ),
        CheckConstraint("accepted_qty >= 0", name="ck_gr_lines_accepted_non_negative"),
        CheckConstraint("rejected_qty >= 0", name="ck_gr_lines_rejected_non_negative"),
        CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_gr_lines_total_positive"),
        Index("ix_gr_lines_receipt_id", "goods_receipt_id"),
        Index("ix_gr_lines_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    accepted_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    rejected_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True
    )
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manufacturing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    goods_receipt: Mapped["GoodsReceipt"] = relationship(
        "GoodsReceipt",
        back_populates="lines",
        foreign_keys=[goods_receipt_id],
        primaryjoin="GoodsReceiptLine.goods_receipt_id == GoodsReceipt.id",
    )
    product = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="GoodsReceiptLine.product_id == Product.id",
        viewonly=True,
    )
    po_line = relationship(
        "PurchaseOrderLine",
        foreign_keys=[purchase_order_line_id],
        primaryjoin="GoodsReceiptLine.purchase_order_line_id == PurchaseOrderLine.id",
        viewonly=True,
    )
