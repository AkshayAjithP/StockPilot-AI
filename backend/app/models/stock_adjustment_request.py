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


ADJUSTMENT_REQUEST_STATUSES: tuple[str, ...] = (
    "PENDING_APPROVAL",
    "APPROVED",
    "REJECTED",
    "CANCELLED",
)

ADJUSTMENT_REQUEST_TYPES: tuple[str, ...] = (
    "INCREASE",
    "DECREASE",
)

ADJUSTMENT_REQUEST_REASON_CODES: tuple[str, ...] = (
    "CYCLE_COUNT",
    "DAMAGED",
    "EXPIRED",
    "FOUND",
    "THEFT_LOSS",
    "DATA_CORRECTION",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class StockAdjustmentRequest(Base):
    """Controlled stock adjustment approval request (G-07).

    Submitting a request never mutates InventoryBalance or StockLedgerEntry.
    Only atomic approval creates the posted StockAdjustment and immutable StockLedgerEntry.
    """

    __tablename__ = "stock_adjustment_requests"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "request_number",
            name="uq_stock_adj_requests_company_number",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_stock_adj_requests_company_warehouse",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_stock_adj_requests_company_product",
        ),
        CheckConstraint(
            f"adjustment_type IN ({_sql_in(ADJUSTMENT_REQUEST_TYPES)})",
            name="ck_stock_adj_requests_type",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(ADJUSTMENT_REQUEST_STATUSES)})",
            name="ck_stock_adj_requests_status",
        ),
        CheckConstraint(
            f"reason_code IN ({_sql_in(ADJUSTMENT_REQUEST_REASON_CODES)})",
            name="ck_stock_adj_requests_reason_code",
        ),
        CheckConstraint("quantity > 0", name="ck_stock_adj_requests_qty_positive"),
        CheckConstraint("quantity_delta != 0", name="ck_stock_adj_requests_delta_nonzero"),
        CheckConstraint(
            "system_on_hand_at_request >= 0",
            name="ck_stock_adj_requests_sys_on_hand_non_neg",
        ),
        Index(
            "ix_stock_adj_requests_company_status_submitted",
            "company_id",
            "status",
            "submitted_at",
        ),
        Index(
            "ix_stock_adj_requests_company_wh_status",
            "company_id",
            "warehouse_id",
            "status",
        ),
        Index(
            "ix_stock_adj_requests_requester",
            "company_id",
            "requested_by_id",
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
    request_number: Mapped[str] = mapped_column(String(64), nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    system_on_hand_at_request: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    system_reserved_at_request: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    expected_on_hand_after: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_APPROVAL"
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    stock_adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_adjustments.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_ledger.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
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
        primaryjoin="StockAdjustmentRequest.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="StockAdjustmentRequest.product_id == Product.id",
        viewonly=True,
    )
    requested_by: Mapped["User"] = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by: Mapped["User | None"] = relationship("User", foreign_keys=[reviewed_by_id])
