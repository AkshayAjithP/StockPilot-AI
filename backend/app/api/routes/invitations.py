import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_user_manager, require_user_manager_with_csrf
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import MessageResponse
from app.schemas.invitations import (
    AcceptInvitationIn,
    InvitationCreateIn,
    InvitationOut,
    InvitationValidateOut,
)
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession
from app.services.invitation_service import (
    InvitationError,
    accept_invitation,
    create_invitation,
    list_invitations,
    resend_invitation,
    revoke_invitation,
    validate_invitation_token,
)

router = APIRouter(prefix="/invitations", tags=["User Invitations"])


@router.get("", response_model=list[InvitationOut])
def list_invitations_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    auth_session: AuthenticatedSession = Depends(require_user_manager),
    db: Session = Depends(get_db),
) -> list[InvitationOut]:
    try:
        return list_invitations(db, actor=auth_session.user, status_filter=status_filter)
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation_endpoint(
    payload: InvitationCreateIn,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> InvitationOut:
    try:
        inv = create_invitation(
            db,
            actor=auth_session.user,
            payload=payload,
            app_settings=app_settings,
        )
        record_audit_event_safe(
            db,
            action="invitation.created",
            entity_type="invitation",
            entity_id=inv.id,
            entity_label=inv.email,
            actor=auth_session.user,
            company_id=inv.company_id,
            company_name=inv.company_name,
            metadata={"role": inv.role, "delivery_status": inv.delivery_status},
        )
        return inv
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{invitation_id}/resend", response_model=InvitationOut)
def resend_invitation_endpoint(
    invitation_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> InvitationOut:
    try:
        inv = resend_invitation(
            db,
            actor=auth_session.user,
            invitation_id=invitation_id,
            app_settings=app_settings,
        )
        record_audit_event_safe(
            db,
            action="invitation.resent",
            entity_type="invitation",
            entity_id=inv.id,
            entity_label=inv.email,
            actor=auth_session.user,
            company_id=inv.company_id,
            company_name=inv.company_name,
            metadata={"delivery_status": inv.delivery_status},
        )
        return inv
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation_endpoint(
    invitation_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    db: Session = Depends(get_db),
) -> InvitationOut:
    try:
        inv = revoke_invitation(db, actor=auth_session.user, invitation_id=invitation_id)
        record_audit_event_safe(
            db,
            action="invitation.revoked",
            entity_type="invitation",
            entity_id=inv.id,
            entity_label=inv.email,
            actor=auth_session.user,
            company_id=inv.company_id,
            company_name=inv.company_name,
        )
        return inv
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# --- Public invitation validation & acceptance ---


@router.get("/validate", response_model=InvitationValidateOut)
def validate_invitation_endpoint(
    token: str = Query(min_length=16, max_length=512),
    db: Session = Depends(get_db),
) -> InvitationValidateOut:
    try:
        return validate_invitation_token(db, raw_token=token)
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/accept", response_model=MessageResponse)
def accept_invitation_endpoint(
    payload: AcceptInvitationIn,
    db: Session = Depends(get_db),
) -> MessageResponse:
    try:
        result = accept_invitation(db, payload=payload)
        record_audit_event_safe(
            db,
            action="invitation.accepted",
            entity_type="invitation",
            outcome="SUCCESS",
        )
        return MessageResponse(message=result["message"])
    except InvitationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
