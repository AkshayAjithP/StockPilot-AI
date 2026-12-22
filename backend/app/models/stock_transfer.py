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


TRANSFER_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_RECEIVED",
    "FULLY_RECEIVED",
    "CANCELLED",
)

TRANSFER_HISTORY_ACTIONS: tuple[str, ...] = (
    "CREATED",
    "UPDATED",
    "SUBMITTED",
    "APPROVED",
    "CANCELLED",
    "DISPATCHED",
    "RECEIPT_POSTED",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class StockTransferSequence(Base):
    """Per-company DB-backed sequence for concurrent Transfer, Dispatch, and Receipt numbers."""

    __tablename__ = "stock_transfer_sequences"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), primary_key=True
    )
    transfer_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    dispatch_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    receipt_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now)


class StockTransfer(Base):
    """Inter-warehouse stock transfer within a single company."""

    __tablename__ = "stock_transfers"
    __table_args__ = (
        UniqueConstraint("company_id", "transfer_number", name="uq_stock_transfers_company_number"),
        UniqueConstraint("company_id", "id", name="uq_stock_transfers_company_id"),
        ForeignKeyConstraint(
            ["company_id", "source_warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_transfers_company_src_wh",
        ),
        ForeignKeyConstraint(
            ["company_id", "destination_warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_transfers_company_dst_wh",
        ),
        CheckConstraint("source_warehouse_id <> destination_warehouse_id", name="ck_stock_transfers_diff_warehouses"),
        CheckConstraint(f"status IN ({_sql_in(TRANSFER_STATUSES)})", name="ck_stock_transfers_status_valid"),
        Index("ix_stock_transfers_company_status", "company_id", "status"),
        Index("ix_stock_transfers_company_src_wh", "company_id", "source_warehouse_id"),
        Index("ix_stock_transfers_company_dst_wh", "company_id", "destination_warehouse_id"),
        Index("ix_stock_transfers_company_date", "company_id", "transfer_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    destination_warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    transfer_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT", server_default="DRAFT")
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_by_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    dispatched_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    received_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    cancelled_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now)

    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], primaryjoin="StockTransfer.source_warehouse_id == Warehouse.id", viewonly=True)
    destination_warehouse = relationship("Warehouse", foreign_keys=[destination_warehouse_id], primaryjoin="StockTransfer.destination_warehouse_id == Warehouse.id", viewonly=True)
    created_by = relationship("User", foreign_keys=[created_by_id])
    submitted_by = relationship("User", foreign_keys=[submitted_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    dispatched_by = relationship("User", foreign_keys=[dispatched_by_id])
    received_by = relationship("User", foreign_keys=[received_by_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])
    lines: Mapped[list["StockTransferLine"]] = relationship(
        "StockTransferLine", back_populates="transfer", order_by="StockTransferLine.line_number"
    )
    history: Mapped[list["StockTransferHistory"]] = relationship(
        "StockTransferHistory", back_populates="transfer", order_by="StockTransferHistory.created_at"
    )
    dispatches: Mapped[list["StockTransferDispatch"]] = relationship(
        "StockTransferDispatch", back_populates="transfer", order_by="StockTransferDispatch.dispatch_date.desc()"
    )
    receipts: Mapped[list["StockTransferReceipt"]] = relationship(
        "StockTransferReceipt", back_populates="transfer", order_by="StockTransferReceipt.receipt_date.desc()"
    )


class StockTransferLine(Base):
    __tablename__ = "stock_transfer_lines"
    __table_args__ = (
        UniqueConstraint("transfer_id", "line_number", name="uq_st_lines_transfer_line_number"),
        UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_lines_company_transfer_id"),
        ForeignKeyConstraint(
            ["company_id", "transfer_id"],
            ["stock_transfers.company_id", "stock_transfers.id"],
            ondelete="RESTRICT",
            name="fk_st_lines_company_transfer",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_st_lines_company_product",
        ),
        CheckConstraint("requested_qty > 0", name="ck_st_lines_requested_positive"),
        CheckConstraint("approved_qty >= 0", name="ck_st_lines_approved_non_negative"),
        CheckConstraint("dispatched_qty >= 0", name="ck_st_lines_dispatched_non_negative"),
        CheckConstraint("received_accepted_qty >= 0", name="ck_st_lines_rec_accepted_non_negative"),
        CheckConstraint("received_rejected_qty >= 0", name="ck_st_lines_rec_rejected_non_negative"),
        Index("ix_st_lines_transfer_id", "transfer_id"),
        Index("ix_st_lines_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    uom: Mapped[str] = mapped_column(String(50), nullable=False)
    requested_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    approved_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    dispatched_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    received_accepted_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    received_rejected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    transfer: Mapped["StockTransfer"] = relationship(
        "StockTransfer", back_populates="lines", foreign_keys=[transfer_id], primaryjoin="StockTransferLine.transfer_id == StockTransfer.id"
    )
    product = relationship("Product", foreign_keys=[product_id], primaryjoin="StockTransferLine.product_id == Product.id", viewonly=True)


class StockTransferHistory(Base):
    __tablename__ = "stock_transfer_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "transfer_id"],
            ["stock_transfers.company_id", "stock_transfers.id"],
            ondelete="RESTRICT",
            name="fk_st_history_company_transfer",
        ),
        CheckConstraint(f"action IN ({_sql_in(TRANSFER_HISTORY_ACTIONS)})", name="ck_st_history_action_valid"),
        Index("ix_st_history_transfer_created", "transfer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    transfer: Mapped["StockTransfer"] = relationship(
        "StockTransfer", back_populates="history", foreign_keys=[transfer_id], primaryjoin="StockTransferHistory.transfer_id == StockTransfer.id"
    )
    actor = relationship("User", foreign_keys=[actor_id])


class StockTransferDispatch(Base):
    __tablename__ = "stock_transfer_dispatches"
    __table_args__ = (
        UniqueConstraint("company_id", "dispatch_number", name="uq_st_dispatches_company_number"),
        UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_dispatches_company_transfer_id"),
        ForeignKeyConstraint(
            ["company_id", "transfer_id"],
            ["stock_transfers.company_id", "stock_transfers.id"],
            ondelete="RESTRICT",
            name="fk_st_dispatches_company_transfer",
        ),
        Index(
            "uq_st_dispatches_company_idem",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dispatch_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    dispatch_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dispatched_by_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    transfer: Mapped["StockTransfer"] = relationship(
        "StockTransfer", back_populates="dispatches", foreign_keys=[transfer_id], primaryjoin="StockTransferDispatch.transfer_id == StockTransfer.id"
    )
    dispatched_by = relationship("User", foreign_keys=[dispatched_by_id])
    lines: Mapped[list["StockTransferDispatchLine"]] = relationship("StockTransferDispatchLine", back_populates="dispatch")


class StockTransferDispatchLine(Base):
    __tablename__ = "stock_transfer_dispatch_lines"
    __table_args__ = (
        UniqueConstraint("dispatch_id", "transfer_line_id", name="uq_st_dispatch_lines_pair"),
        ForeignKeyConstraint(
            ["company_id", "transfer_id", "dispatch_id"],
            ["stock_transfer_dispatches.company_id", "stock_transfer_dispatches.transfer_id", "stock_transfer_dispatches.id"],
            ondelete="RESTRICT",
            name="fk_st_dispatch_lines_dispatch",
        ),
        ForeignKeyConstraint(
            ["company_id", "transfer_id", "transfer_line_id"],
            ["stock_transfer_lines.company_id", "stock_transfer_lines.transfer_id", "stock_transfer_lines.id"],
            ondelete="RESTRICT",
            name="fk_st_dispatch_lines_line",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_st_dispatch_lines_product",
        ),
        CheckConstraint("dispatched_qty > 0", name="ck_st_dispatch_lines_qty_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dispatch_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dispatched_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manufacturing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    dispatch: Mapped["StockTransferDispatch"] = relationship(
        "StockTransferDispatch", back_populates="lines", foreign_keys=[dispatch_id], primaryjoin="StockTransferDispatchLine.dispatch_id == StockTransferDispatch.id"
    )
    product = relationship("Product", foreign_keys=[product_id], primaryjoin="StockTransferDispatchLine.product_id == Product.id", viewonly=True)


class StockTransferReceipt(Base):
    __tablename__ = "stock_transfer_receipts"
    __table_args__ = (
        UniqueConstraint("company_id", "receipt_number", name="uq_st_receipts_company_number"),
        UniqueConstraint("company_id", "transfer_id", "id", name="uq_st_receipts_company_transfer_id"),
        ForeignKeyConstraint(
            ["company_id", "transfer_id"],
            ["stock_transfers.company_id", "stock_transfers.id"],
            ondelete="RESTRICT",
            name="fk_st_receipts_company_transfer",
        ),
        ForeignKeyConstraint(
            ["company_id", "destination_warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_st_receipts_company_dst_wh",
        ),
        Index(
            "uq_st_receipts_company_idem",
            "company_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    destination_warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    receipt_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    receipt_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_by_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    transfer: Mapped["StockTransfer"] = relationship(
        "StockTransfer", back_populates="receipts", foreign_keys=[transfer_id], primaryjoin="StockTransferReceipt.transfer_id == StockTransfer.id"
    )
    destination_warehouse = relationship("Warehouse", foreign_keys=[destination_warehouse_id], primaryjoin="StockTransferReceipt.destination_warehouse_id == Warehouse.id", viewonly=True)
    received_by = relationship("User", foreign_keys=[received_by_id])
    lines: Mapped[list["StockTransferReceiptLine"]] = relationship("StockTransferReceiptLine", back_populates="receipt")


class StockTransferReceiptLine(Base):
    __tablename__ = "stock_transfer_receipt_lines"
    __table_args__ = (
        UniqueConstraint("receipt_id", "transfer_line_id", name="uq_st_receipt_lines_pair"),
        ForeignKeyConstraint(
            ["company_id", "transfer_id", "receipt_id"],
            ["stock_transfer_receipts.company_id", "stock_transfer_receipts.transfer_id", "stock_transfer_receipts.id"],
            ondelete="RESTRICT",
            name="fk_st_receipt_lines_receipt",
        ),
        ForeignKeyConstraint(
            ["company_id", "transfer_id", "transfer_line_id"],
            ["stock_transfer_lines.company_id", "stock_transfer_lines.transfer_id", "stock_transfer_lines.id"],
            ondelete="RESTRICT",
            name="fk_st_receipt_lines_line",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_st_receipt_lines_product",
        ),
        CheckConstraint("accepted_qty >= 0", name="ck_st_receipt_lines_accepted_non_negative"),
        CheckConstraint("rejected_qty >= 0", name="ck_st_receipt_lines_rejected_non_negative"),
        CheckConstraint("accepted_qty + rejected_qty > 0", name="ck_st_receipt_lines_total_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    receipt_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    transfer_line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    accepted_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    rejected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"), server_default="0")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("stock_ledger.id", ondelete="RESTRICT"), nullable=True)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    serial_numbers_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    destination_bin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_bins.id", ondelete="SET NULL"), nullable=True
    )

    receipt: Mapped["StockTransferReceipt"] = relationship(
        "StockTransferReceipt", back_populates="lines", foreign_keys=[receipt_id], primaryjoin="StockTransferReceiptLine.receipt_id == StockTransferReceipt.id"
    )
    product = relationship("Product", foreign_keys=[product_id], primaryjoin="StockTransferReceiptLine.product_id == Product.id", viewonly=True)
