from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import MessageResponse
from app.schemas.invitations import ForgotPasswordIn, ResetPasswordIn
from app.services.audit_service import record_audit_event_safe
from app.services.login_throttle_service import resolve_client_ip
from app.services.password_reset_service import (
    PasswordResetError,
    request_password_reset,
    reset_password_with_token,
)

router = APIRouter(prefix="/auth", tags=["Password Recovery"])


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password_endpoint(
    payload: ForgotPasswordIn,
    request: Request,
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> MessageResponse:
    client_ip = resolve_client_ip(request, app_settings)
    try:
        message = request_password_reset(
            db,
            email=str(payload.email),
            client_ip=client_ip,
            app_settings=app_settings,
        )
        record_audit_event_safe(
            db,
            action="auth.password_reset.requested",
            entity_type="password_reset",
            outcome="SUCCESS",
        )
        return MessageResponse(message=message)
    except PasswordResetError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
            headers={"Retry-After": str(app_settings.password_reset_window_minutes * 60)}
            if exc.status_code == 429
            else None,
        ) from exc


@router.post("/reset-password", response_model=MessageResponse)
def reset_password_endpoint(
    payload: ResetPasswordIn,
    db: Session = Depends(get_db),
) -> MessageResponse:
    try:
        message = reset_password_with_token(db, payload=payload)
        record_audit_event_safe(
            db,
            action="auth.password_reset.completed",
            entity_type="password_reset",
            outcome="SUCCESS",
            metadata={"sessions_revoked": True},
        )
        return MessageResponse(message=message)
    except PasswordResetError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
