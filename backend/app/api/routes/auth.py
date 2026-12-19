from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, verify_csrf_for_session
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import AuthResponse, LoginRequest, MessageResponse, UserOut
from app.services.auth_service import (
    AuthenticatedSession,
    AuthenticationError,
    authenticate_user,
    create_session,
    revoke_session,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(
    response: Response,
    *,
    raw_token: str,
    csrf_token: str,
    max_age_seconds: int | None,
    settings: Settings,
) -> None:
    cookie_kwargs: dict = {
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "path": "/",
    }
    if settings.normalized_cookie_domain:
        cookie_kwargs["domain"] = settings.normalized_cookie_domain
    if max_age_seconds is not None:
        cookie_kwargs["max_age"] = max_age_seconds

    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        **cookie_kwargs,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        **cookie_kwargs,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    cookie_kwargs: dict = {
        "path": "/",
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
    }
    if settings.normalized_cookie_domain:
        cookie_kwargs["domain"] = settings.normalized_cookie_domain

    response.delete_cookie(key=settings.session_cookie_name, httponly=True, **cookie_kwargs)
    response.delete_cookie(key=settings.csrf_cookie_name, httponly=False, **cookie_kwargs)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    try:
        user = authenticate_user(db, payload.email, payload.password)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None

    issued = create_session(
        db,
        user=user,
        remember_me=payload.remember_me,
        settings=settings,
        user_agent=user_agent,
        ip_address=ip_address,
    )

    _set_auth_cookies(
        response,
        raw_token=issued.raw_token,
        csrf_token=issued.session.csrf_token,
        max_age_seconds=issued.max_age_seconds if payload.remember_me else None,
        settings=settings,
    )

    return AuthResponse(
        user=UserOut.model_validate(issued.user),
        csrf_token=issued.session.csrf_token,
    )


@router.get("/me", response_model=AuthResponse)
def get_me(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthResponse:
    return AuthResponse(
        user=UserOut.model_validate(auth_session.user),
        csrf_token=auth_session.session.csrf_token,
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    revoke_session(db, auth_session.session)
    _clear_auth_cookies(response, settings)
    return MessageResponse(message="Signed out successfully.")
