"""Database-backed login rate limiting and temporary account lockout (G-01).

Shared across all Cloud Run instances via PostgreSQL (`login_throttle_buckets`).
Stores only SHA-256 hashes of normalized account identifiers and resolved client
IP addresses — never plaintext emails, IPs, passwords, or session tokens.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import logging
import math

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.login_throttle import LoginThrottleBucket

logger = logging.getLogger(__name__)

THROTTLE_ERROR_MESSAGE = "Too many login attempts. Please wait and try again."
_CLEANUP_BATCH_LIMIT = 100


class LoginThrottledError(Exception):
    """Raised when an account or IP address is temporarily throttled."""

    def __init__(self, retry_after_seconds: int, message: str = THROTTLE_ERROR_MESSAGE) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, int(retry_after_seconds))


class ThrottleUnavailableError(Exception):
    """Raised when the throttle store cannot be checked safely (fail-closed)."""


@dataclass(frozen=True)
class ThrottleStatus:
    allowed: bool
    retry_after_seconds: int = 0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_throttle_key(scope: str, normalized_value: str) -> str:
    payload = f"{scope}:{normalized_value}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def normalize_account_key(email: str) -> str:
    return (email or "").strip().lower()


def _normalize_ip(raw: str | None) -> str:
    candidate = (raw or "").strip()
    if not candidate:
        return "unknown"
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


def _parse_trusted_ip(raw: str) -> str | None:
    candidate = (raw or "").strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def resolve_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP without trusting arbitrary client-supplied headers.

    - Uvicorn runs without `--proxy-headers` / `--forwarded-allow-ips='*'`, so
      `request.client.host` is never rewritten from untrusted `X-Forwarded-For`
      or `X-Real-IP` headers.
    - By default (`login_trusted_proxy_hops == 0`), returns the validated
      `request.client.host` directly (ignores `X-Forwarded-For` and `X-Real-IP`).
    - When `login_trusted_proxy_hops > 0` is explicitly configured after
      verifying the deployment's trusted proxy hop count, extracts the Nth IP
      from the right of `X-Forwarded-For` only if the chain has at least N
      entries and every entry in the trusted suffix is a valid IP address.
      Malformed chains fall back safely to `request.client.host`.
    """
    peer_host = _normalize_ip(request.client.host if request.client else None)
    hops = settings.login_trusted_proxy_hops
    if hops > 0:
        xff = request.headers.get("x-forwarded-for", "")
        parts = [part.strip() for part in xff.split(",") if part.strip()]
        if len(parts) >= hops:
            trusted_suffix = parts[-hops:]
            parsed_suffix = [_parse_trusted_ip(entry) for entry in trusted_suffix]
            if all(parsed is not None for parsed in parsed_suffix):
                return parsed_suffix[0] or peer_host
    return peer_host


def _seconds_until(target: datetime, now: datetime) -> int:
    remaining = (_ensure_utc(target) - _ensure_utc(now)).total_seconds()
    return max(1, math.ceil(remaining))


def cleanup_expired_login_throttle_buckets(
    db: Session,
    *,
    now: datetime | None = None,
    limit: int = _CLEANUP_BATCH_LIMIT,
) -> int:
    """Delete a bounded batch of expired throttle buckets.

    Safe to call opportunistically during login handling or from a scheduled job.
    """
    current = _ensure_utc(now) or _utc_now()
    expired_ids = (
        db.execute(
            select(LoginThrottleBucket.id)
            .where(LoginThrottleBucket.expires_at <= current)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    if not expired_ids:
        return 0
    result = db.execute(
        delete(LoginThrottleBucket).where(LoginThrottleBucket.id.in_(expired_ids))
    )
    return int(result.rowcount or 0)


def check_login_throttle(
    db: Session,
    *,
    email: str,
    client_ip: str,
    now: datetime | None = None,
) -> ThrottleStatus:
    """Check whether either the account or IP bucket is currently locked.

    Does not reveal whether the account exists. Fails closed on DB errors.
    """
    current = _ensure_utc(now) or _utc_now()
    account_hash = _hash_throttle_key("account", normalize_account_key(email))
    ip_hash = _hash_throttle_key("ip", _normalize_ip(client_ip))

    try:
        rows = (
            db.execute(
                select(LoginThrottleBucket).where(
                    (
                        (LoginThrottleBucket.scope == "account")
                        & (LoginThrottleBucket.key_hash == account_hash)
                    )
                    | (
                        (LoginThrottleBucket.scope == "ip")
                        & (LoginThrottleBucket.key_hash == ip_hash)
                    )
                )
            )
            .scalars()
            .all()
        )
    except SQLAlchemyError as exc:
        logger.error("Login throttle check failed: %s", exc.__class__.__name__)
        raise ThrottleUnavailableError("Authentication throttling is temporarily unavailable.") from exc

    max_retry = 0
    for row in rows:
        locked_until = _ensure_utc(row.locked_until)
        if locked_until is not None and locked_until > current:
            retry = _seconds_until(locked_until, current)
            if retry > max_retry:
                max_retry = retry

    if max_retry > 0:
        return ThrottleStatus(allowed=False, retry_after_seconds=max_retry)
    return ThrottleStatus(allowed=True, retry_after_seconds=0)


def _upsert_empty_bucket(
    db: Session,
    *,
    scope: str,
    key_hash: str,
    now: datetime,
    window: timedelta,
) -> None:
    """Atomically ensure a bucket row exists without raising on concurrent insert."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    values = {
        "scope": scope,
        "key_hash": key_hash,
        "failed_attempts": 0,
        "window_started_at": now,
        "locked_until": None,
        "expires_at": now + window,
        "created_at": now,
        "updated_at": now,
    }
    if dialect == "postgresql":
        stmt = pg_insert(LoginThrottleBucket).values(**values).on_conflict_do_nothing(
            index_elements=["scope", "key_hash"]
        )
        db.execute(stmt)
    elif dialect == "sqlite":
        stmt = sqlite_insert(LoginThrottleBucket).values(**values).on_conflict_do_nothing(
            index_elements=["scope", "key_hash"]
        )
        db.execute(stmt)
    else:
        existing = db.execute(
            select(LoginThrottleBucket.id).where(
                LoginThrottleBucket.scope == scope,
                LoginThrottleBucket.key_hash == key_hash,
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(LoginThrottleBucket(**values))
            db.flush()


def _increment_bucket(
    db: Session,
    *,
    scope: str,
    key_hash: str,
    max_attempts: int,
    window: timedelta,
    lockout_duration: timedelta,
    now: datetime,
) -> tuple[bool, int]:
    """Atomically increment a bucket and return (should_return_429, retry_after_seconds).

    Returns `should_return_429=True` if:
    - the bucket was already locked when the increment ran (concurrent burst), OR
    - the increment pushed `failed_attempts > max_attempts`.
    This ensures attempts 1..max_attempts return 401 and attempt max_attempts+1+ return 429,
    even under simultaneous parallel requests.
    """
    _upsert_empty_bucket(db, scope=scope, key_hash=key_hash, now=now, window=window)

    stmt = select(LoginThrottleBucket).where(
        LoginThrottleBucket.scope == scope,
        LoginThrottleBucket.key_hash == key_hash,
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    bucket = db.execute(stmt).scalar_one()

    locked_until = _ensure_utc(bucket.locked_until)
    window_started_at = _ensure_utc(bucket.window_started_at) or now

    # Already actively locked (e.g. raced past initial check under concurrency)
    if locked_until is not None and locked_until > now:
        bucket.failed_attempts += 1
        bucket.updated_at = now
        return True, _seconds_until(locked_until, now)

    # Previous lockout expired or tracking window elapsed -> reset counter
    lock_expired = locked_until is not None and locked_until <= now
    window_expired = (now - window_started_at) >= window
    if lock_expired or window_expired:
        bucket.failed_attempts = 1
        bucket.window_started_at = now
        bucket.locked_until = None
        bucket.expires_at = now + window
        bucket.updated_at = now
        if max_attempts == 1:
            bucket.locked_until = now + lockout_duration
            bucket.expires_at = bucket.locked_until
        return False, 0

    bucket.failed_attempts += 1
    bucket.updated_at = now
    if bucket.failed_attempts >= max_attempts:
        new_locked_until = now + lockout_duration
        was_over_limit = bucket.failed_attempts > max_attempts
        bucket.locked_until = new_locked_until
        bucket.expires_at = new_locked_until
        if was_over_limit:
            return True, _seconds_until(new_locked_until, now)
        return False, 0

    bucket.expires_at = max(_ensure_utc(bucket.expires_at) or now, window_started_at + window)
    return False, 0


def record_failed_login(
    db: Session,
    *,
    email: str,
    client_ip: str,
    settings: Settings,
    now: datetime | None = None,
) -> ThrottleStatus:
    """Atomically record a failed login attempt for both account and IP buckets."""
    current = _ensure_utc(now) or _utc_now()
    account_hash = _hash_throttle_key("account", normalize_account_key(email))
    ip_hash = _hash_throttle_key("ip", _normalize_ip(client_ip))

    try:
        # Lock buckets in deterministic scope order ("account" before "ip") to avoid deadlocks.
        account_throttled, account_retry = _increment_bucket(
            db,
            scope="account",
            key_hash=account_hash,
            max_attempts=settings.login_max_failed_attempts,
            window=timedelta(minutes=settings.login_account_window_minutes),
            lockout_duration=timedelta(minutes=settings.login_account_lockout_minutes),
            now=current,
        )
        ip_throttled, ip_retry = _increment_bucket(
            db,
            scope="ip",
            key_hash=ip_hash,
            max_attempts=settings.login_ip_max_failed_attempts,
            window=timedelta(minutes=settings.login_ip_window_minutes),
            lockout_duration=timedelta(minutes=settings.login_ip_window_minutes),
            now=current,
        )
        cleanup_expired_login_throttle_buckets(db, now=current)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Failed to record login throttle state: %s", exc.__class__.__name__)
        raise ThrottleUnavailableError("Authentication throttling is temporarily unavailable.") from exc

    retry_after = max(account_retry if account_throttled else 0, ip_retry if ip_throttled else 0)
    if account_throttled or ip_throttled:
        return ThrottleStatus(allowed=False, retry_after_seconds=retry_after)
    return ThrottleStatus(allowed=True, retry_after_seconds=0)


def clear_account_throttle(
    db: Session,
    *,
    email: str,
    now: datetime | None = None,
) -> None:
    """Clear only the account-level failed-attempt state on successful authentication.

    Intentionally preserves the IP-level bucket so one legitimate login from a
    shared or attacker IP cannot reset IP-wide brute-force history.
    """
    current = _ensure_utc(now) or _utc_now()
    account_hash = _hash_throttle_key("account", normalize_account_key(email))
    try:
        db.execute(
            delete(LoginThrottleBucket).where(
                LoginThrottleBucket.scope == "account",
                LoginThrottleBucket.key_hash == account_hash,
            )
        )
        cleanup_expired_login_throttle_buckets(db, now=current)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("Failed to clear account throttle bucket: %s", exc.__class__.__name__)
