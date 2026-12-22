import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, verify_csrf_for_session
from app.db.session import get_db
from app.schemas.pagination import PaginatedResult
from app.services.auth_service import AuthenticatedSession
from app.services.notification_service import (
    count_unread_notifications,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    user_id: uuid.UUID | None
    event_type: str
    severity: str
    title: str
    message: str
    entity_type: str | None
    entity_id: uuid.UUID | None
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class UnreadCountOut(BaseModel):
    unread_count: int


class MarkAllReadOut(BaseModel):
    updated_count: int


@router.get("", response_model=PaginatedResult[NotificationOut])
def list_notifications_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    unread_only: bool = Query(default=False),
    severity: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    rows, total, total_pages = list_notifications(
        db,
        actor=auth_session.user,
        company_id=company_id,
        warehouse_id=warehouse_id,
        unread_only=unread_only,
        severity=severity,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[NotificationOut](
        items=[NotificationOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/unread-count", response_model=UnreadCountOut)
def get_unread_count_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    return UnreadCountOut(
        unread_count=count_unread_notifications(
            db,
            actor=auth_session.user,
            company_id=company_id,
            warehouse_id=warehouse_id,
        )
    )


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def mark_read_endpoint(
    notification_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
):
    note = mark_notification_read(
        db,
        actor=auth_session.user,
        notification_id=notification_id,
    )
    if note is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    return NotificationOut.model_validate(note)


@router.post("/mark-all-read", response_model=MarkAllReadOut)
def mark_all_read_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
):
    updated = mark_all_notifications_read(
        db,
        actor=auth_session.user,
        company_id=company_id,
        warehouse_id=warehouse_id,
    )
    return MarkAllReadOut(updated_count=updated)
