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
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InventoryCostBalance(Base):
    """Moving Weighted Average Cost (WAC) carrying cost state per (company, warehouse, product).

    Does NOT duplicate on-hand quantities (InventoryBalance remains authoritative for qty).
    `is_valued=False` / `average_unit_cost=NULL` explicitly flags unvalued inventory.
    """

    __tablename__ = "inventory_cost_balances"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "warehouse_id",
            "product_id",
            name="uq_inv_cost_balances_company_wh_prod",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_inv_cost_balances_company_wh",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_inv_cost_balances_company_prod",
        ),
        CheckConstraint(
            "average_unit_cost IS NULL OR average_unit_cost >= 0",
            name="ck_inv_cost_balances_avg_non_neg",
        ),
        Index("ix_inv_cost_balances_company_wh", "company_id", "warehouse_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    average_unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    total_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    is_valued: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="InventoryCostBalance.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="InventoryCostBalance.product_id == Product.id",
        viewonly=True,
    )


class InventoryValuationMovement(Base):
    """Immutable append-only valuation movement record linked to StockLedgerEntry (G-06)."""

    __tablename__ = "inventory_valuation_movements"
    __table_args__ = (
        CheckConstraint("unit_cost >= 0", name="ck_inv_val_mov_unit_cost_non_neg"),
        Index("ix_inv_val_mov_company_created", "company_id", "created_at"),
        Index("ix_inv_val_mov_company_wh_prod", "company_id", "warehouse_id", "product_id"),
        Index(
            "uq_inv_val_mov_company_idem",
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
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    stock_ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_ledger.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    source_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="InventoryValuationMovement.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="InventoryValuationMovement.product_id == Product.id",
        viewonly=True,
    )
