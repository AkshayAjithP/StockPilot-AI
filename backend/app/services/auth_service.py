import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import Settings
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models import Company, User, UserRole, UserSession


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


_ACTIVITY_UPDATE_INTERVAL = timedelta(minutes=5)


def parse_user_agent(user_agent: str | None) -> tuple[str, str, str]:
    """Safely derive (browser, platform, device_description) without trusting client labels."""
    if not user_agent or not user_agent.strip():
        return "Unknown browser", "Unknown OS", "Unknown device"

    ua = user_agent[:512]
    ua_lower = ua.lower()

    # Browser detection (order matters because Edge/Opera include Chrome/Safari)
    if "edg/" in ua_lower or "edge/" in ua_lower:
        browser = "Microsoft Edge"
    elif "opr/" in ua_lower or "opera/" in ua_lower:
        browser = "Opera"
    elif "firefox/" in ua_lower:
        browser = "Firefox"
    elif "chrome/" in ua_lower or "crios/" in ua_lower:
        browser = "Chrome"
    elif "safari/" in ua_lower:
        browser = "Safari"
    elif "curl/" in ua_lower:
        browser = "cURL"
    elif "python" in ua_lower or "httpx" in ua_lower:
        browser = "HTTP Client"
    else:
        browser = "Unknown browser"

    # Platform detection
    if "iphone" in ua_lower:
        platform = "iOS"
        device = "iPhone"
    elif "ipad" in ua_lower:
        platform = "iPadOS"
        device = "iPad"
    elif "android" in ua_lower:
        platform = "Android"
        device = "Android device"
    elif "mac os x" in ua_lower or "macintosh" in ua_lower:
        platform = "macOS"
        device = "Mac"
    elif "windows" in ua_lower:
        platform = "Windows"
        device = "Windows PC"
    elif "linux" in ua_lower:
        platform = "Linux"
        device = "Linux device"
    else:
        platform = "Unknown OS"
        device = "Unknown device"

    if browser != "Unknown browser" and device != "Unknown device":
        description = f"{browser} on {device}"
    elif browser != "Unknown browser":
        description = browser
    else:
        description = device

    return browser, platform, description


class AuthenticationError(Exception):
    """Raised when credentials or session validation fail."""


class InvalidPasswordError(Exception):
    """Raised when the current password check fails during a password change."""


class ConflictError(Exception):
    """Raised when updating a unique field conflicts with an existing record."""


@dataclass(frozen=True)
class AuthenticatedSession:
    user: User
    session: UserSession


@dataclass(frozen=True)
class IssuedSession:
    user: User
    session: UserSession
    raw_token: str
    max_age_seconds: int


def authenticate_user(db: Session, email: str, password: str) -> User:
    normalized_email = email.strip().lower()
    stmt = (
        select(User)
        .options(joinedload(User.company), selectinload(User.warehouse_assignments))
        .where(User.email == normalized_email)
    )
    user = db.execute(stmt).scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password.")

    if not user.is_active:
        raise AuthenticationError("This account is currently disabled. Contact your administrator.")
    if user.role != UserRole.SUPERADMIN.value and (user.company is None or not user.company.is_active):
        raise AuthenticationError("This account is currently disabled. Contact your administrator.")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    user.last_login_at = _utc_now()
    db.flush()
    return user


def create_session(
    db: Session,
    *,
    user: User,
    remember_me: bool,
    settings: Settings,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> IssuedSession:
    raw_token = generate_session_token()
    csrf_token = generate_csrf_token()
    token_hash = hash_session_token(raw_token)

    ttl = (
        timedelta(days=settings.remember_me_ttl_days)
        if remember_me
        else timedelta(hours=settings.session_ttl_hours)
    )
    now = _utc_now()
    expires_at = now + ttl

    session = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        csrf_token=csrf_token,
        remember_me=remember_me,
        expires_at=expires_at,
        created_at=now,
        last_activity_at=now,
        user_agent=user_agent[:512] if user_agent else None,
        ip_address=ip_address[:64] if ip_address else None,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    db.refresh(user)

    return IssuedSession(
        user=user,
        session=session,
        raw_token=raw_token,
        max_age_seconds=int(ttl.total_seconds()),
    )


def get_active_session(db: Session, raw_token: str | None) -> AuthenticatedSession | None:
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    stmt = (
        select(UserSession)
        .options(
            joinedload(UserSession.user).joinedload(User.company),
            joinedload(UserSession.user).selectinload(User.warehouse_assignments),
        )
        .where(UserSession.token_hash == token_hash)
    )
    session = db.execute(stmt).scalar_one_or_none()
    if session is None:
        return None
    if session.revoked_at is not None:
        return None
    now = _utc_now()
    if _ensure_utc(session.expires_at) <= now:
        return None
    if not session.user.is_active:
        return None
    if session.user.role != UserRole.SUPERADMIN.value and (
        session.user.company is None or not session.user.company.is_active
    ):
        return None

    # Throttled activity update — never extends expires_at and avoids writing on every request.
    if (
        session.last_activity_at is None
        or (now - _ensure_utc(session.last_activity_at)) >= _ACTIVITY_UPDATE_INTERVAL
    ):
        db.execute(
            update(UserSession)
            .where(UserSession.id == session.id, UserSession.revoked_at.is_(None))
            .values(last_activity_at=now)
        )
        db.commit()
        session.last_activity_at = now

    return AuthenticatedSession(user=session.user, session=session)


def revoke_session(db: Session, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = _utc_now()
        db.add(session)
        db.commit()


def revoke_all_user_sessions(db: Session, user_id: uuid.UUID, *, commit: bool = True) -> int:
    """Revoke all active sessions belonging to the given user."""
    result = db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_utc_now())
    )
    if commit:
        db.commit()
    return int(result.rowcount or 0)


def list_active_user_sessions(db: Session, *, user_id: uuid.UUID) -> list[UserSession]:
    """Return active, non-expired sessions for the given user, newest first."""
    now = _utc_now()
    stmt = (
        select(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_activity_at.desc().nulls_last(), UserSession.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def revoke_user_session_by_id(
    db: Session,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    commit: bool = False,
) -> UserSession | None:
    """Atomically revoke one active session belonging to the given user.

    Returns the session if it was active and belonged to the user, else None.
    Never exposes whether another user's session ID exists.
    """
    now = _utc_now()
    session = db.execute(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    ).scalar_one_or_none()
    if session is None:
        return None

    result = db.execute(
        update(UserSession)
        .where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    if int(result.rowcount or 0) == 0:
        return None
    session.revoked_at = now
    if commit:
        db.commit()
    return session


def revoke_other_user_sessions(
    db: Session,
    *,
    user_id: uuid.UUID,
    current_session_id: uuid.UUID,
    commit: bool = False,
) -> int:
    """Atomically revoke all other active sessions for the given user, preserving current session."""
    now = _utc_now()
    result = db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.id != current_session_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .values(revoked_at=now)
    )
    if commit:
        db.commit()
    return int(result.rowcount or 0)


def update_user_username(db: Session, *, user: User, new_email: str) -> User:
    """Update the authenticated user's login email/username while enforcing uniqueness."""
    normalized_email = new_email.strip().lower()
    if user.email == normalized_email:
        return user

    existing = db.execute(
        select(User.id).where(User.email == normalized_email, User.id != user.id)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("That username (email address) is already in use.")

    user.email = normalized_email
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("That username (email address) is already in use.") from exc

    db.refresh(user)
    return user


def change_user_password(
    db: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
) -> int:
    """Verify current password, store new Argon2id hash, and revoke all user sessions atomically."""
    if not verify_password(current_password, user.password_hash):
        raise InvalidPasswordError("Current password is incorrect.")

    user.password_hash = hash_password(new_password)
    db.add(user)
    revoked_count = revoke_all_user_sessions(db, user.id, commit=False)
    db.commit()
    return revoked_count


def seed_initial_company_and_admin(
    db: Session,
    *,
    company_name: str,
    company_slug: str,
    admin_email: str,
    admin_full_name: str,
    admin_password: str,
) -> tuple[bool, bool]:
    """Idempotently seed the initial company and administrator account.

    Returns (company_created, user_created).
    """
    normalized_slug = company_slug.strip().lower()
    normalized_email = admin_email.strip().lower()

    company = db.execute(select(Company).where(Company.slug == normalized_slug)).scalar_one_or_none()
    company_created = False
    if company is None:
        company = Company(
            code=normalized_slug.upper(),
            name=company_name.strip(),
            slug=normalized_slug,
            is_active=True,
        )
        db.add(company)
        db.flush()
        company_created = True

    existing_by_email = db.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    existing_superadmin = db.execute(
        select(User).where(
            User.role.in_((UserRole.SUPERADMIN.value, "admin")),
        )
    ).scalars().first()

    user_created = False
    if existing_by_email is None and existing_superadmin is None:
        user = User(
            company_id=None,
            email=normalized_email,
            full_name=admin_full_name.strip(),
            password_hash=hash_password(admin_password),
            role=UserRole.SUPERADMIN.value,
            is_active=True,
        )
        db.add(user)
        user_created = True

    db.commit()
    return company_created, user_created
