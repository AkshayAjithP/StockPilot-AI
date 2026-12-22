import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, verify_csrf_for_session
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import (
    ActiveSessionOut,
    ActiveSessionsListResponse,
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RevokeOtherSessionsResponse,
    RevokeSessionResponse,
    UpdateUsernameRequest,
    UserOut,
)
from app.services.audit_service import record_audit_event, record_audit_event_safe
from app.services.auth_service import (
    AuthenticatedSession,
    AuthenticationError,
    ConflictError,
    InvalidPasswordError,
    authenticate_user,
    change_user_password,
    create_session,
    list_active_user_sessions,
    parse_user_agent,
    revoke_other_user_sessions,
    revoke_session,
    revoke_user_session_by_id,
    update_user_username,
)
from app.services.login_throttle_service import (
    THROTTLE_ERROR_MESSAGE,
    ThrottleUnavailableError,
    check_login_throttle,
    clear_account_throttle,
    record_failed_login,
    resolve_client_ip,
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
    client_ip = resolve_client_ip(request, settings)

    try:
        throttle_status = check_login_throttle(
            db,
            email=payload.email,
            client_ip=client_ip,
        )
    except ThrottleUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable.",
        ) from exc

    if not throttle_status.allowed:
        record_audit_event_safe(
            db,
            action="auth.login.throttled",
            entity_type="session",
            outcome="FAILURE",
            actor_email=payload.email,
            metadata={"reason": "rate_limited", "retry_after_seconds": throttle_status.retry_after_seconds},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=THROTTLE_ERROR_MESSAGE,
            headers={"Retry-After": str(throttle_status.retry_after_seconds)},
        )

    try:
        user = authenticate_user(db, payload.email, payload.password)
    except AuthenticationError as exc:
        try:
            updated_throttle = record_failed_login(
                db,
                email=payload.email,
                client_ip=client_ip,
                settings=settings,
            )
        except ThrottleUnavailableError as throttle_exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service is temporarily unavailable.",
            ) from throttle_exc

        if not updated_throttle.allowed:
            record_audit_event_safe(
                db,
                action="auth.login.throttled",
                entity_type="session",
                outcome="FAILURE",
                actor_email=payload.email,
                metadata={"reason": "threshold_reached", "retry_after_seconds": updated_throttle.retry_after_seconds},
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=THROTTLE_ERROR_MESSAGE,
                headers={"Retry-After": str(updated_throttle.retry_after_seconds)},
            ) from exc

        record_audit_event_safe(
            db,
            action="auth.login.failed",
            entity_type="session",
            outcome="FAILURE",
            actor_email=payload.email,
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    clear_account_throttle(db, email=payload.email)

    user_agent = request.headers.get("user-agent")
    ip_address = client_ip if client_ip != "unknown" else None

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

    record_audit_event_safe(
        db,
        action="auth.login.succeeded",
        entity_type="session",
        entity_id=issued.session.id,
        entity_label=issued.user.email,
        actor=issued.user,
        metadata={"remember_me": payload.remember_me},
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
    record_audit_event_safe(
        db,
        action="auth.logout",
        entity_type="session",
        entity_id=auth_session.session.id,
        entity_label=auth_session.user.email,
        actor=auth_session.user,
    )
    _clear_auth_cookies(response, settings)
    return MessageResponse(message="Signed out successfully.")


@router.patch("/me/username", response_model=AuthResponse)
def update_username(
    payload: UpdateUsernameRequest,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> AuthResponse:
    try:
        updated_user = update_user_username(
            db,
            user=auth_session.user,
            new_email=str(payload.email),
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    record_audit_event_safe(
        db,
        action="auth.username.updated",
        entity_type="user",
        entity_id=updated_user.id,
        entity_label=updated_user.email,
        actor=updated_user,
        changes={"email": updated_user.email},
    )

    return AuthResponse(
        user=UserOut.model_validate(updated_user),
        csrf_token=auth_session.session.csrf_token,
    )


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    try:
        change_user_password(
            db,
            user=auth_session.user,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except InvalidPasswordError as exc:
        record_audit_event_safe(
            db,
            action="auth.password.changed",
            entity_type="user",
            entity_id=auth_session.user.id,
            entity_label=auth_session.user.email,
            actor=auth_session.user,
            outcome="FAILURE",
            metadata={"reason": "invalid_current_password"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    record_audit_event(
        db,
        action="auth.password.changed",
        entity_type="user",
        entity_id=auth_session.user.id,
        entity_label=auth_session.user.email,
        actor=auth_session.user,
        metadata={"sessions_revoked": True},
    )
    db.commit()
    _clear_auth_cookies(response, settings)
    return MessageResponse(
        message="Password updated successfully. All active sessions have been revoked. Please sign in again."
    )


@router.get("/sessions", response_model=ActiveSessionsListResponse)
def list_sessions(
    auth_session: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> ActiveSessionsListResponse:
    rows = list_active_user_sessions(db, user_id=auth_session.user.id)
    current_id = auth_session.session.id
    items: list[ActiveSessionOut] = []
    for sess in rows:
        browser, platform, description = parse_user_agent(sess.user_agent)
        items.append(
            ActiveSessionOut(
                id=sess.id,
                is_current=(sess.id == current_id),
                created_at=sess.created_at,
                last_activity_at=sess.last_activity_at,
                expires_at=sess.expires_at,
                remember_me=sess.remember_me,
                browser=browser,
                platform=platform,
                device_description=description,
                ip_address=sess.ip_address,
            )
        )
    # Current session always appears first
    items.sort(key=lambda s: (not s.is_current, -(s.last_activity_at or s.created_at).timestamp()))
    return ActiveSessionsListResponse(sessions=items, total=len(items))


@router.post("/sessions/revoke-others", response_model=RevokeOtherSessionsResponse)
def revoke_other_sessions(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> RevokeOtherSessionsResponse:
    revoked_count = revoke_other_user_sessions(
        db,
        user_id=auth_session.user.id,
        current_session_id=auth_session.session.id,
        commit=False,
    )
    record_audit_event(
        db,
        action="auth.other_sessions_revoked",
        entity_type="session",
        entity_label=auth_session.user.email,
        actor=auth_session.user,
        metadata={"revoked_count": revoked_count},
        commit=False,
    )
    db.commit()
    return RevokeOtherSessionsResponse(
        message=(
            f"Revoked {revoked_count} other active session{'s' if revoked_count != 1 else ''}."
            if revoked_count > 0
            else "No other active sessions to revoke."
        ),
        revoked_count=revoked_count,
    )


@router.delete("/sessions/{session_id}", response_model=RevokeSessionResponse)
def revoke_one_session(
    session_id: uuid.UUID,
    response: Response,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RevokeSessionResponse:
    is_current = session_id == auth_session.session.id
    revoked = revoke_user_session_by_id(
        db,
        user_id=auth_session.user.id,
        session_id=session_id,
        commit=False,
    )
    if revoked is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active session not found.",
        )

    browser, platform, description = parse_user_agent(revoked.user_agent)
    record_audit_event(
        db,
        action="auth.current_session_revoked" if is_current else "auth.session_revoked",
        entity_type="session",
        entity_label=auth_session.user.email,
        actor=auth_session.user,
        metadata={
            "revoked_current": is_current,
            "device": description,
            "browser": browser,
            "platform": platform,
        },
        commit=False,
    )
    db.commit()

    if is_current:
        _clear_auth_cookies(response, settings)
        return RevokeSessionResponse(
            message="Current session revoked. You have been signed out.",
            revoked_current=True,
        )

    return RevokeSessionResponse(
        message="Session revoked successfully.",
        revoked_current=False,
    )
