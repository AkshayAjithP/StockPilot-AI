from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import verify_csrf_token
from app.db.session import get_db
from app.models import SUPERADMIN_ROLES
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
