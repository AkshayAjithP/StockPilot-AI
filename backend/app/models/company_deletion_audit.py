from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CompanyDeletionAudit(Base):
    """Platform-level audit record for permanent company deletions.

    Intentionally holds NO foreign key to `companies` or company-scoped `users`
    so that the record permanently survives deletion of the company itself.
    Never stores passwords, tokens, or secrets.
    """

    __tablename__ = "company_deletion_audits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    deleted_company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    deleted_company_code: Mapped[str] = mapped_column(String(50), nullable=False)
    deleted_company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    initiated_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    initiated_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)  # SUCCESS | FAILED
    deleted_counts: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )
