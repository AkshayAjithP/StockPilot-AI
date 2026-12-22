from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


LOGIN_THROTTLE_SCOPES: tuple[str, ...] = ("account", "ip")


class LoginThrottleBucket(Base):
    """Shared PostgreSQL-backed rate-limit and lockout bucket for login attempts.

    Stores non-reversible SHA-256 hashes of normalized account identifiers and
    resolved client IP addresses so failed-attempt tracking works consistently
    across multiple Cloud Run instances without storing plaintext emails, IPs,
    or passwords.
    """

    __tablename__ = "login_throttle_buckets"
    __table_args__ = (
        UniqueConstraint("scope", "key_hash", name="uq_login_throttle_scope_key_hash"),
        CheckConstraint(
            "scope IN ('account', 'ip')",
            name="ck_login_throttle_scope_valid",
        ),
        CheckConstraint(
            "failed_attempts >= 0",
            name="ck_login_throttle_failed_attempts_non_negative",
        ),
        Index("ix_login_throttle_expires_at", "expires_at"),
        Index("ix_login_throttle_locked_until", "locked_until"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
