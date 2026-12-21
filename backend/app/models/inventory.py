import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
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


MOVEMENT_TYPES: tuple[str, ...] = (
    "OPENING_STOCK",
    "ADJUSTMENT_IN",
    "ADJUSTMENT_OUT",
    "PURCHASE_RECEIPT",
    "TRANSFER_OUT",
    "TRANSFER_IN",
    "SALES_ISSUE",
    "SALES_RETURN",
    "PURCHASE_RETURN",
    "ADJUSTMENT_REVERSAL",
)

ADJUSTMENT_REASON_CODES: tuple[str, ...] = (
    "CYCLE_COUNT",
    "DAMAGED",
    "EXPIRED",
    "FOUND",
    "THEFT_LOSS",
    "DATA_CORRECTION",
    "REVERSAL",
)

ADJUSTMENT_TYPES: tuple[str, ...] = (
    "OPENING_STOCK",
    "ADJUSTMENT",
)

ADJUSTMENT_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "POSTED",
    "CANCELLED",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class InventoryBalance(Base):
    """Current stock balance per (company, warehouse, product).

    Mutable read/lock state updated atomically alongside immutable StockLedgerEntry rows.
    `available_qty` is strictly `on_hand_qty - reserved_qty`; `incoming_qty` is excluded until received.
    """

    __tablename__ = "inventory_balances"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "warehouse_id",
            "product_id",
            name="uq_inventory_balances_company_wh_product",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_inventory_balances_company_warehouse",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_inventory_balances_company_product",
        ),
        CheckConstraint("on_hand_qty >= 0", name="ck_inventory_balances_on_hand_non_negative"),
        CheckConstraint("reserved_qty >= 0", name="ck_inventory_balances_reserved_non_negative"),
        CheckConstraint("incoming_qty >= 0", name="ck_inventory_balances_incoming_non_negative"),
        CheckConstraint(
            "low_stock_threshold >= 0",
            name="ck_inventory_balances_threshold_non_negative",
        ),
        CheckConstraint(
            "reserved_qty <= on_hand_qty",
            name="ck_inventory_balances_reserved_lte_on_hand",
        ),
        Index("ix_inventory_balances_company_warehouse", "company_id", "warehouse_id"),
        Index("ix_inventory_balances_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    on_hand_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    reserved_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    incoming_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    low_stock_threshold: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    available_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        Computed("on_hand_qty - reserved_qty", persisted=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped["Company"] = relationship("Company")
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="InventoryBalance.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="InventoryBalance.product_id == Product.id",
        viewonly=True,
    )


class StockLedgerEntry(Base):
    """Immutable append-only stock movement ledger.

    Never UPDATE or DELETE rows; corrections must post a reversing entry referencing `reversed_entry_id`.
    """

    __tablename__ = "stock_ledger"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_ledger_company_warehouse",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_ledger_company_product",
        ),
        CheckConstraint(
            f"movement_type IN ({_sql_in(MOVEMENT_TYPES)})",
            name="ck_stock_ledger_movement_type",
        ),
        CheckConstraint("quantity_delta != 0", name="ck_stock_ledger_quantity_delta_nonzero"),
        CheckConstraint("previous_on_hand >= 0", name="ck_stock_ledger_prev_on_hand_non_neg"),
        CheckConstraint("new_on_hand >= 0", name="ck_stock_ledger_new_on_hand_non_neg"),
        CheckConstraint("previous_reserved >= 0", name="ck_stock_ledger_prev_reserved_non_neg"),
        CheckConstraint("new_reserved >= 0", name="ck_stock_ledger_new_reserved_non_neg"),
        Index(
            "ix_stock_ledger_company_wh_product_created",
            "company_id",
            "warehouse_id",
            "product_id",
            "created_at",
        ),
        Index("ix_stock_ledger_company_warehouse", "company_id", "warehouse_id"),
        Index("ix_stock_ledger_company_product", "company_id", "product_id"),
        Index(
            "ix_stock_ledger_company_movement_date",
            "company_id",
            "movement_type",
            "transaction_date",
        ),
        Index("ix_stock_ledger_company_reference", "company_id", "reference_type", "reference_id"),
        Index("ix_stock_ledger_company_txn_date", "company_id", "transaction_date"),
        Index(
            "uq_stock_ledger_company_idempotency_key",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_stock_ledger_reversed_entry_id",
            "reversed_entry_id",
            unique=True,
            postgresql_where=text("reversed_entry_id IS NOT NULL"),
            sqlite_where=text("reversed_entry_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    previous_on_hand: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    new_on_hand: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    previous_reserved: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    new_reserved: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    reference_type: Mapped[str] = mapped_column(String(50), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    reversed_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_ledger.id", ondelete="RESTRICT"),
        nullable=True,
    )

    company: Mapped["Company"] = relationship("Company")
    created_by: Mapped["User"] = relationship("User")
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="StockLedgerEntry.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="StockLedgerEntry.product_id == Product.id",
        viewonly=True,
    )
    reversed_entry: Mapped["StockLedgerEntry | None"] = relationship(
        "StockLedgerEntry",
        remote_side=[id],
        foreign_keys=[reversed_entry_id],
    )


class StockAdjustment(Base):
    """Header document for Opening Stock and manual Stock Adjustments / Reversals."""

    __tablename__ = "stock_adjustments"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "adjustment_number",
            name="uq_stock_adjustments_company_number",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_adjustments_company_warehouse",
        ),
        CheckConstraint(
            f"adjustment_type IN ({_sql_in(ADJUSTMENT_TYPES)})",
            name="ck_stock_adjustments_type",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(ADJUSTMENT_STATUSES)})",
            name="ck_stock_adjustments_status",
        ),
        CheckConstraint(
            f"reason_code IS NULL OR reason_code IN ({_sql_in(ADJUSTMENT_REASON_CODES)})",
            name="ck_stock_adjustments_reason_code",
        ),
        Index("ix_stock_adjustments_company_warehouse", "company_id", "warehouse_id"),
        Index("ix_stock_adjustments_company_type_status", "company_id", "adjustment_type", "status"),
        Index("ix_stock_adjustments_company_txn_date", "company_id", "transaction_date"),
        Index(
            "uq_stock_adjustments_company_idempotency_key",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_stock_adjustments_reversal_of_id",
            "reversal_of_adjustment_id",
            unique=True,
            postgresql_where=text("reversal_of_adjustment_id IS NOT NULL"),
            sqlite_where=text("reversal_of_adjustment_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    adjustment_number: Mapped[str] = mapped_column(String(64), nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="POSTED")
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    posted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reversal_of_adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_adjustments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped["Company"] = relationship("Company")
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="StockAdjustment.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    created_by: Mapped["User"] = relationship("User", foreign_keys=[created_by_id])
    posted_by: Mapped["User | None"] = relationship("User", foreign_keys=[posted_by_id])
    reversal_of: Mapped["StockAdjustment | None"] = relationship(
        "StockAdjustment",
        remote_side=[id],
        foreign_keys=[reversal_of_adjustment_id],
    )
    lines: Mapped[list["StockAdjustmentLine"]] = relationship(
        "StockAdjustmentLine",
        back_populates="adjustment",
        cascade="all, delete-orphan",
    )


class StockAdjustmentLine(Base):
    """Line item belonging to a StockAdjustment header."""

    __tablename__ = "stock_adjustment_lines"
    __table_args__ = (
        UniqueConstraint(
            "adjustment_id",
            "product_id",
            name="uq_stock_adjustment_lines_adjustment_product",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_adjustment_lines_company_product",
        ),
        CheckConstraint("quantity_delta != 0", name="ck_stock_adjustment_lines_qty_nonzero"),
        Index("ix_stock_adjustment_lines_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    adjustment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_adjustments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)

    adjustment: Mapped["StockAdjustment"] = relationship("StockAdjustment", back_populates="lines")
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="StockAdjustmentLine.product_id == Product.id",
        viewonly=True,
    )
