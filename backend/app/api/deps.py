import uuid

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import verify_csrf_token
from app.db.session import get_db
from app.models import (
    MASTER_DATA_READ_ROLES,
    MASTER_DATA_ROLES,
    SUPERADMIN_ROLES,
    SUPPLIER_READ_ROLES,
    USER_MANAGER_ROLES,
    Company,
    User,
    UserRole,
)
from app.services.auth_service import AuthenticatedSession, get_active_session


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedSession:
    raw_token = request.cookies.get(settings.session_cookie_name)
    auth_session = get_active_session(db, raw_token)
    if auth_session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return auth_session


def verify_csrf_for_session(
    request: Request,
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    provided_csrf = request.headers.get("X-CSRF-Token")
    if not verify_csrf_token(provided_csrf, auth_session.session.csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
    return auth_session


def require_superadmin(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPERADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin access is required.",
        )
    return auth_session


def require_superadmin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPERADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin access is required.",
        )
    return auth_session


def require_master_data_admin(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required.",
        )
    return auth_session


def require_master_data_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required.",
        )
    return auth_session


def require_master_data_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resource.",
        )
    return auth_session


def require_supplier_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPPLIER_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view suppliers.",
        )
    return auth_session


def require_user_manager(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in USER_MANAGER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User management permission is required.",
        )
    return auth_session


def require_user_manager_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in USER_MANAGER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User management permission is required.",
        )
    return auth_session


def resolve_list_company_id(
    actor: User, requested_company_id: uuid.UUID | None
) -> uuid.UUID | None:
    if actor.role == UserRole.SUPERADMIN.value:
        return requested_company_id
    return actor.company_id


def resolve_target_company_id(actor: User) -> uuid.UUID | None:
    if actor.role == UserRole.SUPERADMIN.value:
        return None
    return actor.company_id


def resolve_create_company_id(
    db: Session, actor: User, requested_company_id: uuid.UUID | None
) -> uuid.UUID:
    if actor.role == UserRole.SUPERADMIN.value:
        if requested_company_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Company is required when creating records as Super Admin.",
            )
        company = db.scalar(select(Company).where(Company.id == requested_company_id))
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected company was not found.",
            )
        if not company.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot create records for a deactivated company.",
            )
        return requested_company_id

    if actor.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active company.",
        )
    return actor.company_id
