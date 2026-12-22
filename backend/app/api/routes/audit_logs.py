from datetime import date, datetime, time, timezone
import math
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_session
from app.db.session import get_db
from app.models import AuditEvent, User, UserRole
from app.schemas.audit import AuditEventOut, PaginatedAuditEventsOut
from app.services.auth_service import AuthenticatedSession

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


def _apply_actor_scope(
    stmt,
    actor: User,
    requested_company_id: uuid.UUID | None,
    requested_warehouse_id: uuid.UUID | None,
):
    if actor.role == UserRole.WAREHOUSE_STAFF.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view audit logs.",
        )

    if actor.role == UserRole.SUPERADMIN.value:
        if requested_company_id is not None:
            stmt = stmt.where(AuditEvent.company_id == requested_company_id)
        if requested_warehouse_id is not None:
            stmt = stmt.where(AuditEvent.warehouse_id == requested_warehouse_id)
        return stmt

    if actor.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active company.",
        )

    if requested_company_id is not None and requested_company_id != actor.company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access audit logs for another company.",
        )
    stmt = stmt.where(AuditEvent.company_id == actor.company_id)

    if actor.role == UserRole.WAREHOUSE_MANAGER.value:
        allowed_whs = set(actor.assigned_warehouse_ids)
        if requested_warehouse_id is not None:
            if requested_warehouse_id not in allowed_whs:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You cannot access audit logs for an unassigned warehouse.",
                )
            stmt = stmt.where(AuditEvent.warehouse_id == requested_warehouse_id)
        elif allowed_whs:
            stmt = stmt.where(AuditEvent.warehouse_id.in_(allowed_whs))
        else:
            stmt = stmt.where(AuditEvent.id.is_(None))
        return stmt

    # Company Admin
    if requested_warehouse_id is not None:
        stmt = stmt.where(AuditEvent.warehouse_id == requested_warehouse_id)
    return stmt


@router.get("", response_model=PaginatedAuditEventsOut)
def list_audit_logs_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    actor_user_id: uuid.UUID | None = Query(default=None),
    action: str | None = Query(default=None, max_length=100),
    entity_type: str | None = Query(default=None, max_length=64),
    outcome: str | None = Query(default=None, max_length=16),
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> PaginatedAuditEventsOut:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_from cannot be after date_to.",
        )

    stmt = _apply_actor_scope(
        select(AuditEvent),
        auth_session.user,
        company_id,
        warehouse_id,
    )

    if date_from is not None:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(AuditEvent.occurred_at >= start_dt)
    if date_to is not None:
        end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        stmt = stmt.where(AuditEvent.occurred_at <= end_dt)
    if actor_user_id is not None:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if action and action.strip():
        stmt = stmt.where(AuditEvent.action == action.strip())
    if entity_type and entity_type.strip():
        stmt = stmt.where(AuditEvent.entity_type == entity_type.strip())
    if outcome and outcome.strip():
        stmt = stmt.where(AuditEvent.outcome == outcome.strip().upper())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                AuditEvent.action.ilike(pattern),
                AuditEvent.entity_type.ilike(pattern),
                AuditEvent.entity_label.ilike(pattern),
                AuditEvent.actor_email_snapshot.ilike(pattern),
                AuditEvent.company_name_snapshot.ilike(pattern),
                AuditEvent.event_id.ilike(pattern),
            )
        )

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    paged_stmt = (
        stmt.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = db.execute(paged_stmt).scalars().all()
    return PaginatedAuditEventsOut(
        items=[AuditEventOut.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{audit_id}", response_model=AuditEventOut)
def get_audit_log_detail_endpoint(
    audit_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> AuditEventOut:
    stmt = _apply_actor_scope(
        select(AuditEvent).where(AuditEvent.id == audit_id),
        auth_session.user,
        None,
        None,
    )
    item = db.execute(stmt).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit event not found.")
    return AuditEventOut.model_validate(item)
