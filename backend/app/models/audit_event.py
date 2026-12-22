from datetime import datetime, timezone
import uuid

from sqlalchemy import CheckConstraint, DateTime, Index, JSON, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


AUDIT_OUTCOMES: tuple[str, ...] = ("SUCCESS", "FAILURE")
AUDIT_SOURCES: tuple[str, ...] = ("API", "SYSTEM", "WORKER")


class AuditEvent(Base):
    """Append-only platform and company-scoped audit trail.

    Intentionally holds NO foreign keys to `companies`, `users`, or `warehouses`
    so that historical audit records survive company/user/warehouse deletion.
    Protected by a PostgreSQL trigger blocking UPDATE and DELETE unconditionally.
    Never stores passwords, hashes, tokens, session IDs, cookies, or secrets.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("outcome IN ('SUCCESS', 'FAILURE')", name="ck_audit_events_outcome_valid"),
        CheckConstraint("source IN ('API', 'SYSTEM', 'WORKER')", name="ck_audit_events_source_valid"),
        Index("ix_audit_events_occurred_id", "occurred_at", "id"),
        Index("ix_audit_events_company_occurred", "company_id", "occurred_at"),
        Index("ix_audit_events_warehouse_occurred", "warehouse_id", "occurred_at"),
        Index("ix_audit_events_actor_occurred", "actor_user_id", "occurred_at"),
        Index("ix_audit_events_action_occurred", "action", "occurred_at"),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_email_snapshot: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_role_snapshot: Mapped[str | None] = mapped_column(String(50), nullable=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    company_name_snapshot: Mapped[str | None] = mapped_column(String(200), nullable=True)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(
        String(16), nullable=False, default="SUCCESS", server_default=text("'SUCCESS'")
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="API", server_default=text("'API'")
    )
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    changes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
