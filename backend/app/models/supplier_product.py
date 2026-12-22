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


class SupplierProduct(Base):
    """Supplier-Product Catalogue association (G-16).

    Stores current commercial terms (supplier SKU, unit price, currency, MOQ, lead time,
    preferred flag) per (company, supplier, product). Never overwrites historical PO prices.
    """

    __tablename__ = "supplier_products"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "supplier_id",
            "product_id",
            name="uq_supplier_products_company_supplier_product",
        ),
        ForeignKeyConstraint(
            ["company_id", "supplier_id"],
            ["suppliers.company_id", "suppliers.id"],
            ondelete="RESTRICT",
            name="fk_supplier_products_company_supplier",
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"],
            ["products.company_id", "products.id"],
            ondelete="RESTRICT",
            name="fk_supplier_products_company_product",
        ),
        CheckConstraint("unit_price >= 0", name="ck_supplier_products_price_non_neg"),
        CheckConstraint("min_order_qty IS NULL OR min_order_qty > 0", name="ck_supplier_products_moq_positive"),
        CheckConstraint("lead_time_days IS NULL OR lead_time_days >= 0", name="ck_supplier_products_lead_non_neg"),
        CheckConstraint("NOT (is_preferred AND NOT is_active)", name="ck_supplier_products_preferred_active"),
        Index(
            "uq_supplier_products_preferred_per_product",
            "company_id",
            "product_id",
            unique=True,
            postgresql_where=text("is_preferred = true"),
            sqlite_where=text("is_preferred = 1"),
        ),
        Index(
            "uq_supplier_products_company_supplier_sku",
            "company_id",
            "supplier_id",
            "supplier_sku",
            unique=True,
            postgresql_where=text("supplier_sku IS NOT NULL"),
            sqlite_where=text("supplier_sku IS NOT NULL"),
        ),
        Index("ix_supplier_products_company_supplier", "company_id", "supplier_id"),
        Index("ix_supplier_products_company_product", "company_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    supplier_sku: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplier_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    min_order_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_preferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped["Company"] = relationship("Company")
    supplier: Mapped["Supplier"] = relationship(
        "Supplier",
        foreign_keys=[supplier_id],
        primaryjoin="SupplierProduct.supplier_id == Supplier.id",
        viewonly=True,
    )
    product: Mapped["Product"] = relationship(
        "Product",
        foreign_keys=[product_id],
        primaryjoin="SupplierProduct.product_id == Product.id",
        viewonly=True,
    )
