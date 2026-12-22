"""Self-service Forgot Password and Reset Password service.

Security guarantees:
- Returns identical generic message whether or not the account exists.
- Independent rate limiting by account hash and IP hash (never triggers G-01 login lockout).
- CSPRNG token; SHA-256 hash stored only; 30-minute default expiry.
- New reset request revokes all prior unused tokens for that user.
- Atomic token consumption + Argon2id password update + revocation of ALL active sessions.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password
from app.models import PasswordResetToken, User, UserRole
from app.schemas.invitations import ResetPasswordIn
from app.services.auth_service import revoke_all_user_sessions
from app.services.email_service import send_password_reset_email

GENERIC_RESET_MESSAGE = (
    "If an account exists for this email, password reset instructions will be sent."
)


class PasswordResetError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _hash_value(prefix: str, value: str) -> str:
    return hashlib.sha256(f"{prefix}:{value.strip().lower()}".encode("utf-8")).hexdigest()


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def request_password_reset(
    db: Session,
    *,
    email: str,
    client_ip: str,
    app_settings: Settings,
) -> str:
    """Handle Forgot Password request with enumeration protection & independent throttling."""
    normalized_email = email.strip().lower()
    account_hash = _hash_value("reset_account", normalized_email)
    ip_hash = _hash_value("reset_ip", client_ip or "unknown")
    now = _utc_now()
    window_start = now - timedelta(minutes=app_settings.password_reset_window_minutes)

    acct_count = int(
        db.scalar(
            select(func.count(PasswordResetToken.id)).where(
                PasswordResetToken.account_key_hash == account_hash,
                PasswordResetToken.created_at >= window_start,
            )
        )
        or 0
    )
    ip_count = int(
        db.scalar(
            select(func.count(PasswordResetToken.id)).where(
                PasswordResetToken.request_ip_hash == ip_hash,
                PasswordResetToken.created_at >= window_start,
            )
        )
        or 0
    )
    if (
        acct_count >= app_settings.password_reset_max_requests
        or ip_count >= app_settings.password_reset_max_requests * 4
    ):
        raise PasswordResetError(
            "Too many password reset requests. Please wait before trying again.",
            status_code=429,
        )

    user = db.scalar(select(User).where(User.email == normalized_email))
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    expires_at = now + timedelta(minutes=app_settings.password_reset_ttl_minutes)

    # Record request for throttling even for unknown emails (enumeration resistance)
    if user is None or not user.is_active:
        db.add(
            PasswordResetToken(
                user_id=None,
                account_key_hash=account_hash,
                request_ip_hash=ip_hash,
                token_hash=token_hash,
                expires_at=now,  # immediately expired; never usable
                revoked_at=now,
                created_at=now,
            )
        )
        db.commit()
        return GENERIC_RESET_MESSAGE

    # Check company active status for non-superadmin users
    if user.role != UserRole.SUPERADMIN.value and (user.company is None or not user.company.is_active):
        db.add(
            PasswordResetToken(
                user_id=None,
                account_key_hash=account_hash,
                request_ip_hash=ip_hash,
                token_hash=token_hash,
                expires_at=now,
                revoked_at=now,
                created_at=now,
            )
        )
        db.commit()
        return GENERIC_RESET_MESSAGE

    # Revoke any previously issued unused reset tokens for this user
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    reset_row = PasswordResetToken(
        user_id=user.id,
        account_key_hash=account_hash,
        request_ip_hash=ip_hash,
        token_hash=token_hash,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(reset_row)
    db.commit()

    send_password_reset_email(
        app_settings,
        to_email=user.email,
        full_name=user.full_name,
        raw_token=raw_token,
        expires_minutes=app_settings.password_reset_ttl_minutes,
    )
    return GENERIC_RESET_MESSAGE


def reset_password_with_token(db: Session, *, payload: ResetPasswordIn) -> str:
    token_hash = _hash_token(payload.token)
    stmt = select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    reset_row = db.execute(stmt).scalar_one_or_none()
    now = _utc_now()

    if (
        reset_row is None
        or reset_row.user_id is None
        or reset_row.used_at is not None
        or reset_row.revoked_at is not None
        or _ensure_utc(reset_row.expires_at) <= now
    ):
        raise PasswordResetError(
            "This password reset link is invalid or has expired.",
            status_code=400,
        )

    user = db.get(User, reset_row.user_id)
    if user is None or not user.is_active:
        raise PasswordResetError(
            "This password reset link is invalid or has expired.",
            status_code=400,
        )

    user.password_hash = hash_password(payload.new_password)
    reset_row.used_at = now
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.id != reset_row.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    revoke_all_user_sessions(db, user.id, commit=False)
    db.commit()
    return "Your password has been reset successfully. You can now sign in with your new password."
