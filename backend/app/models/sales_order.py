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


SO_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_FULFILLED",
    "FULLY_FULFILLED",
    "CANCELLED",
)

SO_DISCOUNT_TYPES: tuple[str, ...] = (
    "NONE",
    "PERCENT",
    "AMOUNT",
)

GOODS_ISSUE_STATUSES: tuple[str, ...] = (
    "POSTED",
    "REVERSED",
)

SO_HISTORY_ACTIONS: tuple[str, ...] = (
    "CREATED",
    "UPDATED",
    "SUBMITTED",
    "APPROVED",
    "CANCELLED",
    "GOODS_ISSUED",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class SalesOrderSequence(Base):
    """Per-company DB-backed sequence for concurrent SO and GI numbering."""

    __tablename__ = "sales_order_sequences"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    so_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    gi_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )


class SalesOrder(Base):
    """Company-scoped Sales Order header with approval, reservation, and fulfilment lifecycle."""

    __tablename__ = "sales_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "so_number", name="uq_sales_orders_company_so_number"),
        UniqueConstraint("company_id", "id", name="uq_sales_orders_company_id"),
        ForeignKeyConstraint(
            ["company_id", "customer_id"],
            ["customers.company_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_sales_orders_company_customer",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_sales_orders_company_warehouse",
        ),
        CheckConstraint(f"status IN ({_sql_in(SO_STATUSES)})", name="ck_sales_orders_status_valid"),
        CheckConstraint("subtotal_amount >= 0", name="ck_sales_orders_subtotal_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_sales_orders_discount_non_negative"),
        CheckConstraint("tax_amount >= 0", name="ck_sales_orders_tax_non_negative"),
        CheckConstraint("grand_total >= 0", name="ck_sales_orders_grand_total_non_negative"),
        Index("ix_sales_orders_company_status", "company_id", "status"),
        Index("ix_sales_orders_company_warehouse", "company_id", "warehouse_id"),
        Index("ix_sales_orders_company_customer", "company_id", "customer_id"),
        Index("ix_sales_orders_company_order_date", "company_id", "order_date"),
        Index("ix_sales_orders_company_req_date", "company_id", "requested_delivery_date"),
        Index(
            "uq_sales_orders_company_approval_idem",
            "company_id",
            "approval_idempotency_key",
            unique=True,
            postgresql_where=text("approval_idempotency_key IS NOT NULL"),
            sqlite_where=text("approval_idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    so_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    requested_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default="INR")
    customer_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT", server_default="DRAFT")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    insufficient_stock_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approval_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    customer = relationship("Customer", foreign_keys=[customer_id], primaryjoin="SalesOrder.customer_id == Customer.id", viewonly=True)
    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id], primaryjoin="SalesOrder.warehouse_id == Warehouse.id", viewonly=True)
    created_by = relationship("User", foreign_keys=[created_by_id])
    submitted_by = relationship("User", foreign_keys=[submitted_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])
    override_by = relationship("User", foreign_keys=[override_by_id])
    lines: Mapped[list["SalesOrderLine"]] = relationship(
        "SalesOrderLine", back_populates="sales_order", order_by="SalesOrderLine.line_number"
    )
    history: Mapped[list["SalesOrderHistory"]] = relationship(
        "SalesOrderHistory", back_populates="sales_order", order_by="SalesOrderHistory.created_at"
    )
    goods_issues: Mapped[list["GoodsIssue"]] = relationship(
        "GoodsIssue", back_populates="sales_order", order_by="GoodsIssue.issue_date.desc()"
    )


class SalesOrderLine(Base):
    """Line item belonging to a Sales Order."""

    __tablename__ = "sales_order_lines"
    __table_args__ = (
        UniqueConstraint("sales_order_id", "line_number", name="uq_so_lines_so_line_number"),
        UniqueConstraint("company_id", "sales_order_id", "id", name="uq_so_lines_company_so_id"),
        ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_so_lines_company_so",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_so_lines_company_product",
        ),
        CheckConstraint(f"discount_type IN ({_sql_in(SO_DISCOUNT_TYPES)})", name="ck_so_lines_discount_type_valid"),
        CheckConstraint("ordered_qty > 0", name="ck_so_lines_ordered_qty_positive"),
        CheckConstraint("reserved_qty >= 0", name="ck_so_lines_reserved_non_negative"),
        CheckConstraint("fulfilled_qty >= 0", name="ck_so_lines_fulfilled_non_negative"),
        CheckConstraint("unit_price >= 0", name="ck_so_lines_unit_price_non_negative"),
        CheckConstraint("discount_value >= 0", name="ck_so_lines_discount_value_non_negative"),
        CheckConstraint("discount_amount >= 0", name="ck_so_lines_discount_amount_non_negative"),
        CheckConstraint("tax_percent >= 0 AND tax_percent <= 100", name="ck_so_lines_tax_percent_range"),
        CheckConstraint("line_subtotal >= 0", name="ck_so_lines_subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="ck_so_lines_tax_amount_non_negative"),
        CheckConstraint("line_total >= 0", name="ck_so_lines_total_non_negative"),
        Index("ix_so_lines_company_product", "company_id", "product_id"),
        Index("ix_so_lines_so_id", "sales_order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    uom: Mapped[str] = mapped_column(String(50), nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    reserved_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    fulfilled_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0"
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(10), nullable=False, default="NONE", server_default="NONE")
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
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    sales_order: Mapped["SalesOrder"] = relationship(
        "SalesOrder",
        back_populates="lines",
        foreign_keys=[sales_order_id],
        primaryjoin="SalesOrderLine.sales_order_id == SalesOrder.id",
    )
    product = relationship("Product", foreign_keys=[product_id], primaryjoin="SalesOrderLine.product_id == Product.id", viewonly=True)


class SalesOrderHistory(Base):
    """Immutable audit trail for Sales Order transitions and Goods Issues."""

    __tablename__ = "sales_order_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_so_history_company_so",
        ),
        CheckConstraint(f"action IN ({_sql_in(SO_HISTORY_ACTIONS)})", name="ck_so_history_action_valid"),
        Index("ix_so_history_so_created", "sales_order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    sales_order: Mapped["SalesOrder"] = relationship(
        "SalesOrder",
        back_populates="history",
        foreign_keys=[sales_order_id],
        primaryjoin="SalesOrderHistory.sales_order_id == SalesOrder.id",
    )
    actor = relationship("User", foreign_keys=[actor_id])


class GoodsIssue(Base):
    """Posted Goods Issue linked to an approved Sales Order."""

    __tablename__ = "goods_issues"
    __table_args__ = (
        UniqueConstraint("company_id", "issue_number", name="uq_goods_issues_company_issue_number"),
        UniqueConstraint("company_id", "sales_order_id", "id", name="uq_goods_issues_company_so_id"),
        ForeignKeyConstraint(
            ["company_id", "sales_order_id"],
            ["sales_orders.company_id", "sales_orders.id"],
            ondelete="RESTRICT",
            name="fk_goods_issues_company_so",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_goods_issues_company_warehouse",
        ),
        CheckConstraint(f"status IN ({_sql_in(GOODS_ISSUE_STATUSES)})", name="ck_goods_issues_status_valid"),
        Index("ix_goods_issues_company_so", "company_id", "sales_order_id"),
        Index("ix_goods_issues_company_warehouse_date", "company_id", "warehouse_id", "issue_date"),
        Index(
            "uq_goods_issues_company_idempotency_key",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sales_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    issue_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    issue_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSTED", server_default="POSTED")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    sales_order: Mapped["SalesOrder"] = relationship(
        "SalesOrder",
        back_populates="goods_issues",
        foreign_keys=[sales_order_id],
        primaryjoin="GoodsIssue.sales_order_id == SalesOrder.id",
    )
    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id], primaryjoin="GoodsIssue.warehouse_id == Warehouse.id", viewonly=True)
    issued_by = relationship("User", foreign_keys=[issued_by_id])
    lines: Mapped[list["GoodsIssueLine"]] = relationship("GoodsIssueLine", back_populates="goods_issue")


class GoodsIssueLine(Base):
    """Per-SO-line issued quantity linked to its immutable stock_ledger row."""

    __tablename__ = "goods_issue_lines"
    __table_args__ = (
        UniqueConstraint("goods_issue_id", "sales_order_line_id", name="uq_gi_lines_issue_so_line"),
        ForeignKeyConstraint(
            ["company_id", "sales_order_id", "goods_issue_id"],
            ["goods_issues.company_id", "goods_issues.sales_order_id", "goods_issues.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_so_issue",
        ),
        ForeignKeyConstraint(
            ["company_id", "sales_order_id", "sales_order_line_id"],
            ["sales_order_lines.company_id", "sales_order_lines.sales_order_id", "sales_order_lines.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_so_line",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_gi_lines_company_product",
        ),
        CheckConstraint("issued_qty > 0", name="ck_gi_lines_issued_qty_positive"),
        Index("ix_gi_lines_issue_id", "goods_issue_id"),
        Index("ix_gi_lines_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    goods_issue_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sales_order_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    issued_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True
    )
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    goods_issue: Mapped["GoodsIssue"] = relationship(
        "GoodsIssue",
        back_populates="lines",
        foreign_keys=[goods_issue_id],
        primaryjoin="GoodsIssueLine.goods_issue_id == GoodsIssue.id",
    )
    product = relationship("Product", foreign_keys=[product_id], primaryjoin="GoodsIssueLine.product_id == Product.id", viewonly=True)
