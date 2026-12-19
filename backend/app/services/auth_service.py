from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models import Company, User, UserSession


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuthenticationError(Exception):
    """Raised when credentials or session validation fail."""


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
        .options(joinedload(User.company))
        .where(User.email == normalized_email)
    )
    user = db.execute(stmt).scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password.")

    if not user.is_active or not user.company.is_active:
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
    expires_at = _utc_now() + ttl

    session = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        csrf_token=csrf_token,
        remember_me=remember_me,
        expires_at=expires_at,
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
        .options(joinedload(UserSession.user).joinedload(User.company))
        .where(UserSession.token_hash == token_hash)
    )
    session = db.execute(stmt).scalar_one_or_none()
    if session is None:
        return None
    if session.revoked_at is not None:
        return None
    if _ensure_utc(session.expires_at) <= _utc_now():
        return None
    if not session.user.is_active or not session.user.company.is_active:
        return None
    return AuthenticatedSession(user=session.user, session=session)


def revoke_session(db: Session, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = _utc_now()
        db.add(session)
        db.commit()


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
            name=company_name.strip(),
            slug=normalized_slug,
            is_active=True,
        )
        db.add(company)
        db.flush()
        company_created = True

    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    user_created = False
    if user is None:
        user = User(
            company_id=company.id,
            email=normalized_email,
            full_name=admin_full_name.strip(),
            password_hash=hash_password(admin_password),
            role="admin",
            is_active=True,
        )
        db.add(user)
        user_created = True

    db.commit()
    return company_created, user_created
