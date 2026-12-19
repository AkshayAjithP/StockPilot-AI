import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User, UserRole
from app.services.auth_service import ConflictError, revoke_all_user_sessions


class UserNotFoundError(Exception):
    """Raised when a target user does not exist within the acting user's company."""


class SelfActionForbiddenError(Exception):
    """Raised when a Super Admin attempts a disallowed action on their own account."""


def list_company_users(db: Session, company_id: uuid.UUID) -> list[User]:
    stmt = (
        select(User)
        .where(User.company_id == company_id)
        .order_by(User.created_at.desc(), User.email.asc())
    )
    return list(db.execute(stmt).scalars().all())


def create_company_user(
    db: Session,
    *,
    company_id: uuid.UUID,
    full_name: str,
    email: str,
    password: str,
    role: UserRole,
) -> User:
    normalized_email = email.strip().lower()
    normalized_name = full_name.strip()

    existing = db.execute(select(User.id).where(User.email == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("A user with that email address already exists.")

    user = User(
        company_id=company_id,
        full_name=normalized_name,
        email=normalized_email,
        password_hash=hash_password(password),
        role=role.value,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("A user with that email address already exists.") from exc

    db.refresh(user)
    return user


def set_user_active_status(
    db: Session,
    *,
    acting_user: User,
    target_user_id: uuid.UUID,
    is_active: bool,
) -> User:
    if target_user_id == acting_user.id and not is_active:
        raise SelfActionForbiddenError("You cannot deactivate your own Super Admin account.")

    stmt = select(User).where(
        User.id == target_user_id,
        User.company_id == acting_user.company_id,
    )
    target = db.execute(stmt).scalar_one_or_none()
    if target is None:
        raise UserNotFoundError("User not found.")

    target.is_active = is_active
    db.add(target)
    if not is_active:
        revoke_all_user_sessions(db, target.id, commit=False)
    db.commit()
    db.refresh(target)
    return target
