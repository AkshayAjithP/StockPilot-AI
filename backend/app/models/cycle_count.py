import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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


CYCLE_COUNT_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "IN_PROGRESS",
    "PENDING_REVIEW",
    "COMPLETED",
    "CANCELLED",
)

CYCLE_COUNT_SCOPES: tuple[str, ...] = (
    "FULL_WAREHOUSE",
    "SELECTED_PRODUCTS",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class CycleCountSession(Base):
    """Inventory Cycle Count session header (G-14).

    Physical counting NEVER modifies InventoryBalance or StockLedgerEntry directly.
    Discrepancies are reconciled strictly through G-07 StockAdjustmentRequest rows.
    """

    __tablename__ = "cycle_count_sessions"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "session_number",
            name="uq_cycle_count_sessions_company_number",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_cycle_count_sessions_company_warehouse",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(CYCLE_COUNT_STATUSES)})",
            name="ck_cycle_count_sessions_status",
        ),
        CheckConstraint(
            f"scope_type IN ({_sql_in(CYCLE_COUNT_SCOPES)})",
            name="ck_cycle_count_sessions_scope",
        ),
        Index(
            "ix_cycle_count_sessions_company_status",
            "company_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_cycle_count_sessions_company_wh",
            "company_id",
            "warehouse_id",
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
    session_number: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="SELECTED_PRODUCTS")
    blind_count: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    assigned_counter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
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
        primaryjoin="CycleCountSession.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    created_by: Mapped["User"] = relationship("User", foreign_keys=[created_by_id])
    assigned_counter: Mapped["User | None"] = relationship("User", foreign_keys=[assigned_counter_id])
    lines: Mapped[list["CycleCountLine"]] = relationship(
        "CycleCountLine",
        back_populates="session",
        cascade="all, delete-orphan",
    )


class CycleCountLine(Base):
    """Product line within a CycleCountSession."""

    __tablename__ = "cycle_count_lines"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "product_id",
            name="uq_cycle_count_lines_session_product",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_cycle_count_lines_company_product",
        ),
        CheckConstraint(
            "counted_qty IS NULL OR counted_qty >= 0",
            name="ck_cycle_count_lines_counted_non_neg",
        ),
        Index("ix_cycle_count_lines_session", "session_id"),
        Index("ix_cycle_count_lines_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cycle_count_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    uom: Mapped[str] = mapped_column(String(64), nullable=False)
    system_on_hand_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    snapshot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    variance_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    counted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    adjustment_request_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_adjustment_requests.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )

    session: Mapped["CycleCountSession"] = relationship("CycleCountSession", back_populates="lines")
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="CycleCountLine.product_id == Product.id",
        viewonly=True,
    )
    counted_by: Mapped["User | None"] = relationship("User", foreign_keys=[counted_by_id])
    adjustment_request: Mapped["StockAdjustmentRequest | None"] = relationship(
        "StockAdjustmentRequest",
        foreign_keys=[adjustment_request_id],
    )
