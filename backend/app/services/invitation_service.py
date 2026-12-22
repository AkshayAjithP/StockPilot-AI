"""User invitation lifecycle with strict RBAC, hashed single-use tokens, and atomic acceptance."""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.security import hash_password
from app.models import (
    Company,
    User,
    UserInvitation,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)
from app.schemas.invitations import (
    AcceptInvitationIn,
    InvitationCreateIn,
    InvitationOut,
    InvitationValidateOut,
)
from app.services.email_service import send_invitation_email


class InvitationError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


_ROLE_LABELS = {
    UserRole.COMPANY_ADMIN.value: "Company Admin",
    UserRole.WAREHOUSE_MANAGER.value: "Warehouse Manager",
    UserRole.WAREHOUSE_STAFF.value: "Warehouse Staff",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _generate_token_pair() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _to_out(inv: UserInvitation) -> InvitationOut:
    now = _utc_now()
    effective_status = inv.status
    if effective_status == "PENDING" and _ensure_utc(inv.expires_at) <= now:
        effective_status = "EXPIRED"

    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role=inv.role,
        company_id=inv.company_id,
        company_name=inv.company.name if inv.company else None,
        invited_by_id=inv.invited_by_id,
        invited_by_name=inv.invited_by.full_name if inv.invited_by else None,
        assigned_warehouse_ids=[uuid.UUID(w) for w in (inv.assigned_warehouse_ids or [])],
        status=effective_status,
        delivery_status=inv.delivery_status,
        delivery_error=inv.delivery_error,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        last_sent_at=inv.last_sent_at,
        created_at=inv.created_at,
    )


def _resolve_and_authorize_invitation(
    db: Session,
    *,
    actor: User,
    payload: InvitationCreateIn,
) -> tuple[Company, list[uuid.UUID]]:
    role = payload.role.strip()

    if actor.role == UserRole.SUPERADMIN.value:
        if role != UserRole.COMPANY_ADMIN.value:
            raise InvitationError(
                "Super Admins can only invite Company Admin users.",
                status_code=403,
            )
        if payload.company_id is None:
            raise InvitationError("An active company must be selected.", status_code=422)
        company = db.scalar(select(Company).where(Company.id == payload.company_id))
        if company is None or not company.is_active:
            raise InvitationError("Selected company does not exist or is inactive.", status_code=422)
        return company, []

    if actor.role == UserRole.COMPANY_ADMIN.value:
        if role not in {UserRole.WAREHOUSE_MANAGER.value, UserRole.WAREHOUSE_STAFF.value}:
            raise InvitationError(
                "Company Admins can only invite Warehouse Managers or Warehouse Staff.",
                status_code=403,
            )
        if payload.company_id is not None and payload.company_id != actor.company_id:
            raise InvitationError(
                "You cannot invite users into another company.",
                status_code=403,
            )
        company = db.scalar(select(Company).where(Company.id == actor.company_id))
        if company is None or not company.is_active:
            raise InvitationError("Your company is inactive.", status_code=403)
        wh_ids = _validate_company_warehouses(db, company.id, role, payload.assigned_warehouse_ids)
        return company, wh_ids

    if actor.role == UserRole.WAREHOUSE_MANAGER.value:
        if role != UserRole.WAREHOUSE_STAFF.value:
            raise InvitationError(
                "Warehouse Managers can only invite Warehouse Staff.",
                status_code=403,
            )
        if payload.company_id is not None and payload.company_id != actor.company_id:
            raise InvitationError(
                "You cannot invite users into another company.",
                status_code=403,
            )
        company = db.scalar(select(Company).where(Company.id == actor.company_id))
        if company is None or not company.is_active:
            raise InvitationError("Your company is inactive.", status_code=403)
        wh_ids = _validate_company_warehouses(db, company.id, role, payload.assigned_warehouse_ids)
        actor_whs = set(actor.assigned_warehouse_ids)
        if not set(wh_ids).issubset(actor_whs):
            raise InvitationError(
                "Warehouse Managers can only assign Staff to their own assigned warehouses.",
                status_code=403,
            )
        return company, wh_ids

    raise InvitationError("You do not have permission to invite users.", status_code=403)


def _validate_company_warehouses(
    db: Session,
    company_id: uuid.UUID,
    role: str,
    warehouse_ids: list[uuid.UUID],
) -> list[uuid.UUID]:
    deduped = list(dict.fromkeys(warehouse_ids))
    if role == UserRole.WAREHOUSE_STAFF.value and len(deduped) != 1:
        raise InvitationError(
            "Warehouse Staff must be assigned to exactly one active warehouse.",
            status_code=422,
        )
    if role == UserRole.WAREHOUSE_MANAGER.value and len(deduped) < 1:
        raise InvitationError(
            "Warehouse Managers must be assigned to at least one active warehouse.",
            status_code=422,
        )

    valid_whs = (
        db.execute(
            select(Warehouse).where(
                Warehouse.company_id == company_id,
                Warehouse.id.in_(deduped),
            )
        )
        .scalars()
        .all()
    )
    if len(valid_whs) != len(deduped):
        raise InvitationError(
            "One or more selected warehouses do not belong to the target company.",
            status_code=422,
        )
    if any(not w.is_active for w in valid_whs):
        raise InvitationError("All assigned warehouses must be active.", status_code=422)
    return deduped


def create_invitation(
    db: Session,
    *,
    actor: User,
    payload: InvitationCreateIn,
    app_settings: Settings,
) -> InvitationOut:
    company, wh_ids = _resolve_and_authorize_invitation(db, actor=actor, payload=payload)
    email = str(payload.email).strip().lower()

    existing_user = db.scalar(select(User.id).where(User.email == email))
    if existing_user is not None:
        raise InvitationError("An account with this email already exists.", status_code=409)

    now = _utc_now()
    # Mark any expired PENDING invitation as EXPIRED so a fresh invite can proceed cleanly
    stale_invites = (
        db.execute(
            select(UserInvitation).where(
                UserInvitation.company_id == company.id,
                UserInvitation.email == email,
                UserInvitation.status == "PENDING",
            )
        )
        .scalars()
        .all()
    )
    for stale in stale_invites:
        if _ensure_utc(stale.expires_at) <= now:
            stale.status = "EXPIRED"
            stale.updated_at = now
        else:
            raise InvitationError(
                "A pending invitation already exists for this email in the selected company.",
                status_code=409,
            )

    raw_token, token_hash = _generate_token_pair()
    inv = UserInvitation(
        email=email,
        role=payload.role.strip(),
        company_id=company.id,
        invited_by_id=actor.id,
        assigned_warehouse_ids=[str(w) for w in wh_ids],
        token_hash=token_hash,
        status="PENDING",
        delivery_status="PENDING",
        expires_at=now + timedelta(hours=app_settings.invitation_ttl_hours),
        last_sent_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvitationError(
            "A pending invitation already exists for this email in the selected company.",
            status_code=409,
        ) from exc

    result = send_invitation_email(
        app_settings,
        to_email=inv.email,
        company_name=company.name,
        role_label=_ROLE_LABELS.get(inv.role, inv.role),
        inviter_name=actor.full_name,
        raw_token=raw_token,
        expires_hours=app_settings.invitation_ttl_hours,
    )
    inv.delivery_status = "SENT" if result.sent else "FAILED"
    inv.delivery_error = None if result.sent else (result.error or "Delivery failed.")[:500]
    inv.updated_at = _utc_now()
    db.commit()

    loaded = db.scalar(
        select(UserInvitation)
        .options(joinedload(UserInvitation.company), joinedload(UserInvitation.invited_by))
        .where(UserInvitation.id == inv.id)
    )
    return _to_out(loaded or inv)


def list_invitations(db: Session, *, actor: User, status_filter: str | None = None) -> list[InvitationOut]:
    if actor.role == UserRole.WAREHOUSE_STAFF.value:
        raise InvitationError("You do not have permission to view invitations.", status_code=403)

    stmt = (
        select(UserInvitation)
        .options(joinedload(UserInvitation.company), joinedload(UserInvitation.invited_by))
        .order_by(UserInvitation.created_at.desc())
    )
    if actor.role == UserRole.COMPANY_ADMIN.value:
        stmt = stmt.where(UserInvitation.company_id == actor.company_id)
    elif actor.role == UserRole.WAREHOUSE_MANAGER.value:
        stmt = stmt.where(
            UserInvitation.company_id == actor.company_id,
            UserInvitation.role == UserRole.WAREHOUSE_STAFF.value,
        )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(UserInvitation.status == status_filter.upper())

    rows = db.execute(stmt).scalars().all()
    if actor.role == UserRole.WAREHOUSE_MANAGER.value:
        actor_whs = {str(w) for w in actor.assigned_warehouse_ids}
        rows = [r for r in rows if set(r.assigned_warehouse_ids or []).issubset(actor_whs)]
    return [_to_out(r) for r in rows]


def _get_authorized_invitation(db: Session, *, actor: User, invitation_id: uuid.UUID) -> UserInvitation:
    stmt = (
        select(UserInvitation)
        .options(joinedload(UserInvitation.company), joinedload(UserInvitation.invited_by))
        .where(UserInvitation.id == invitation_id)
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    inv = db.execute(stmt).scalar_one_or_none()
    if inv is None:
        raise InvitationError("Invitation not found.", status_code=404)

    if actor.role == UserRole.SUPERADMIN.value:
        return inv
    if actor.role == UserRole.COMPANY_ADMIN.value and inv.company_id == actor.company_id:
        if inv.role == UserRole.COMPANY_ADMIN.value:
            raise InvitationError("Not authorized to manage this invitation.", status_code=403)
        return inv
    if actor.role == UserRole.WAREHOUSE_MANAGER.value and inv.company_id == actor.company_id:
        actor_whs = {str(w) for w in actor.assigned_warehouse_ids}
        if inv.role == UserRole.WAREHOUSE_STAFF.value and set(inv.assigned_warehouse_ids or []).issubset(actor_whs):
            return inv
    raise InvitationError("Not authorized to manage this invitation.", status_code=403)


def resend_invitation(
    db: Session,
    *,
    actor: User,
    invitation_id: uuid.UUID,
    app_settings: Settings,
) -> InvitationOut:
    inv = _get_authorized_invitation(db, actor=actor, invitation_id=invitation_id)
    if inv.status != "PENDING":
        raise InvitationError("Only pending invitations can be resent.", status_code=409)

    now = _utc_now()
    raw_token, token_hash = _generate_token_pair()
    inv.token_hash = token_hash
    inv.expires_at = now + timedelta(hours=app_settings.invitation_ttl_hours)
    inv.last_sent_at = now
    inv.delivery_status = "PENDING"
    inv.delivery_error = None
    inv.updated_at = now
    db.commit()

    result = send_invitation_email(
        app_settings,
        to_email=inv.email,
        company_name=inv.company.name if inv.company else "StockPilot AI",
        role_label=_ROLE_LABELS.get(inv.role, inv.role),
        inviter_name=actor.full_name,
        raw_token=raw_token,
        expires_hours=app_settings.invitation_ttl_hours,
    )
    inv.delivery_status = "SENT" if result.sent else "FAILED"
    inv.delivery_error = None if result.sent else (result.error or "Delivery failed.")[:500]
    inv.updated_at = _utc_now()
    db.commit()
    db.refresh(inv)
    return _to_out(inv)


def revoke_invitation(db: Session, *, actor: User, invitation_id: uuid.UUID) -> InvitationOut:
    inv = _get_authorized_invitation(db, actor=actor, invitation_id=invitation_id)
    if inv.status != "PENDING":
        raise InvitationError("Only pending invitations can be revoked.", status_code=409)
    now = _utc_now()
    inv.status = "REVOKED"
    inv.revoked_at = now
    inv.updated_at = now
    db.commit()
    db.refresh(inv)
    return _to_out(inv)


def validate_invitation_token(db: Session, *, raw_token: str) -> InvitationValidateOut:
    token_hash = _hash_token(raw_token)
    inv = db.scalar(
        select(UserInvitation)
        .options(joinedload(UserInvitation.company))
        .where(UserInvitation.token_hash == token_hash)
    )
    if inv is None or inv.status != "PENDING":
        raise InvitationError("This invitation link is invalid or no longer active.", status_code=400)
    if _ensure_utc(inv.expires_at) <= _utc_now():
        raise InvitationError("This invitation link has expired.", status_code=400)
    return InvitationValidateOut(
        valid=True,
        email=inv.email,
        role=inv.role,
        company_name=inv.company.name if inv.company else "StockPilot AI",
        expires_at=inv.expires_at,
    )


def accept_invitation(db: Session, *, payload: AcceptInvitationIn) -> dict:
    token_hash = _hash_token(payload.token)
    stmt = select(UserInvitation).where(UserInvitation.token_hash == token_hash)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    inv = db.execute(stmt).scalar_one_or_none()
    if inv is None or inv.status != "PENDING":
        raise InvitationError("This invitation link is invalid or has already been used.", status_code=400)

    now = _utc_now()
    if _ensure_utc(inv.expires_at) <= now:
        inv.status = "EXPIRED"
        inv.updated_at = now
        db.commit()
        raise InvitationError("This invitation link has expired.", status_code=400)

    existing_user = db.scalar(select(User).where(User.email == inv.email))
    if existing_user is not None:
        inv.status = "REVOKED"
        inv.revoked_at = now
        inv.updated_at = now
        db.commit()
        raise InvitationError("An account with this email already exists.", status_code=409)

    user = User(
        company_id=inv.company_id,
        email=inv.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.new_password),
        role=inv.role,
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise InvitationError("An account with this email already exists.", status_code=409) from exc

    for raw_wh_id in inv.assigned_warehouse_ids or []:
        db.add(
            UserWarehouseAssignment(
                user_id=user.id,
                warehouse_id=uuid.UUID(raw_wh_id),
            )
        )

    inv.status = "ACCEPTED"
    inv.accepted_at = now
    inv.accepted_user_id = user.id
    inv.updated_at = now

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvitationError("Unable to accept invitation. Please try again.", status_code=409) from exc

    return {"message": "Account activated successfully. You can now sign in."}
