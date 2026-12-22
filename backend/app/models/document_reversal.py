import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


REVERSAL_DOCUMENT_TYPES: tuple[str, ...] = (
    "GOODS_RECEIPT",
    "GOODS_ISSUE",
)

REVERSAL_STATUSES: tuple[str, ...] = (
    "REVERSED",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class DocumentReversal(Base):
    """Immutable reversal record compensating a posted Goods Receipt or Goods Issue (G-08).

    Original GRN, GI, and StockLedgerEntry rows are never edited or deleted.
    The unique constraint on (company_id, document_type, original_document_id) prevents
    duplicate or concurrent full reversals at the database level.
    """

    __tablename__ = "document_reversals"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "reversal_number",
            name="uq_document_reversals_company_number",
        ),
        UniqueConstraint(
            "company_id",
            "document_type",
            "original_document_id",
            name="uq_document_reversals_original_doc",
        ),
        ForeignKeyConstraint(
            ["company_id", "warehouse_id"],
            ["warehouses.company_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_document_reversals_company_warehouse",
        ),
        CheckConstraint(
            f"document_type IN ({_sql_in(REVERSAL_DOCUMENT_TYPES)})",
            name="ck_document_reversals_doc_type",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(REVERSAL_STATUSES)})",
            name="ck_document_reversals_status",
        ),
        Index(
            "ix_document_reversals_company_type_at",
            "company_id",
            "document_type",
            "reversed_at",
        ),
        Index(
            "ix_document_reversals_company_wh",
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
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    original_document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    original_document_number: Mapped[str] = mapped_column(String(64), nullable=False)
    reversal_number: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    parent_order_number: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="REVERSED")
    reversed_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reversed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    line_summary_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    company: Mapped["Company"] = relationship("Company")
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[warehouse_id],
        primaryjoin="DocumentReversal.warehouse_id == Warehouse.id",
        viewonly=True,
    )
    reversed_by: Mapped["User"] = relationship("User", foreign_keys=[reversed_by_id])
