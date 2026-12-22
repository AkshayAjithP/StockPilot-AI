from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


NEGATIVE_STOCK_POLICIES: tuple[str, ...] = ("BLOCK",)


class CompanySettings(Base):
    """Per-company operational, document numbering, and default configuration.

    Intentionally stores only company-scoped settings that are actually enforced
    by backend services and database constraints. Platform-wide auth/session
    settings remain deployment-level environment variables.
    """

    __tablename__ = "company_settings"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_company_settings_company_id"),
        ForeignKeyConstraint(
            ["company_id", "default_warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_company_settings_company_default_warehouse",
        ),
        CheckConstraint(
            "fiscal_year_start_month >= 1 AND fiscal_year_start_month <= 12",
            name="ck_company_settings_fiscal_month_valid",
        ),
        CheckConstraint(
            "negative_stock_policy IN ('BLOCK')",
            name="ck_company_settings_negative_stock_policy",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    base_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default=text("'INR'")
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UTC", server_default=text("'UTC'")
    )
    fiscal_year_start_month: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, server_default=text("4")
    )
    default_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    negative_stock_policy: Mapped[str] = mapped_column(
        String(16), nullable=False, default="BLOCK", server_default=text("'BLOCK'")
    )
    purchase_order_prefix: Mapped[str] = mapped_column(
        String(10), nullable=False, default="PO", server_default=text("'PO'")
    )
    sales_order_prefix: Mapped[str] = mapped_column(
        String(10), nullable=False, default="SO", server_default=text("'SO'")
    )
    stock_transfer_prefix: Mapped[str] = mapped_column(
        String(10), nullable=False, default="TR", server_default=text("'TR'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped["Company"] = relationship("Company")
    default_warehouse: Mapped["Warehouse | None"] = relationship(
        "Warehouse",
        foreign_keys=[default_warehouse_id],
        primaryjoin="CompanySettings.default_warehouse_id == Warehouse.id",
        viewonly=True,
    )
