import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models import Notification, User, UserRole
from app.schemas.pagination import paginate_scalars


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _apply_actor_scope(stmt, *, actor: User, company_id: uuid.UUID | None = None):
    if actor.role == UserRole.SUPERADMIN.value:
        if company_id is not None:
            stmt = stmt.where(Notification.company_id == company_id)
    elif actor.role == UserRole.COMPANY_ADMIN.value:
        stmt = stmt.where(Notification.company_id == actor.company_id)
    else:
        # warehouse_manager / warehouse_staff: strictly own company + assigned warehouses + self/broadcast
        wh_ids = actor.assigned_warehouse_ids
        if wh_ids:
            wh_cond = or_(Notification.warehouse_id.is_(None), Notification.warehouse_id.in_(wh_ids))
        else:
            wh_cond = Notification.warehouse_id.is_(None)
        stmt = stmt.where(
            Notification.company_id == actor.company_id,
            wh_cond,
            or_(Notification.user_id.is_(None), Notification.user_id == actor.id),
        )
    return stmt


def create_notification(
    db: Session,
    *,
    company_id: uuid.UUID,
    event_type: str,
    title: str,
    message: str,
    severity: str = "INFO",
    warehouse_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
) -> Notification:
    """Create a persistent notification idempotently inside the active transaction."""
    if dedupe_key:
        existing = db.execute(
            select(Notification).where(
                Notification.company_id == company_id,
                Notification.dedupe_key == dedupe_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    note = Notification(
        company_id=company_id,
        warehouse_id=warehouse_id,
        user_id=user_id,
        event_type=event_type[:60],
        severity=severity if severity in {"INFO", "WARNING", "CRITICAL"} else "INFO",
        title=title[:160],
        message=message[:500],
        entity_type=entity_type[:60] if entity_type else None,
        entity_id=entity_id,
        dedupe_key=dedupe_key[:160] if dedupe_key else None,
        is_read=False,
        created_at=_utc_now(),
    )
    db.add(note)
    db.flush()
    return note


def list_notifications(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    unread_only: bool = False,
    severity: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Notification], int, int]:
    stmt = _apply_actor_scope(select(Notification), actor=actor, company_id=company_id)
    if warehouse_id is not None:
        stmt = stmt.where(Notification.warehouse_id == warehouse_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    if severity:
        stmt = stmt.where(Notification.severity == severity.upper())
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(Notification.created_at.desc(), Notification.id.desc()),
    )


def count_unread_notifications(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> int:
    stmt = _apply_actor_scope(
        select(func.count(Notification.id)).where(Notification.is_read.is_(False)),
        actor=actor,
        company_id=company_id,
    )
    if warehouse_id is not None:
        stmt = stmt.where(Notification.warehouse_id == warehouse_id)
    return int(db.execute(stmt).scalar_one())


def mark_notification_read(
    db: Session,
    *,
    actor: User,
    notification_id: uuid.UUID,
) -> Notification | None:
    stmt = _apply_actor_scope(
        select(Notification).where(Notification.id == notification_id),
        actor=actor,
    )
    note = db.execute(stmt).scalar_one_or_none()
    if note is None:
        return None
    if not note.is_read:
        note.is_read = True
        note.read_at = _utc_now()
        db.add(note)
        db.commit()
        db.refresh(note)
    return note


def mark_all_notifications_read(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> int:
    id_stmt = _apply_actor_scope(
        select(Notification.id).where(Notification.is_read.is_(False)),
        actor=actor,
        company_id=company_id,
    )
    if warehouse_id is not None:
        id_stmt = id_stmt.where(Notification.warehouse_id == warehouse_id)
    ids = list(db.execute(id_stmt).scalars().all())
    if not ids:
        return 0
    now = _utc_now()
    db.execute(
        update(Notification)
        .where(Notification.id.in_(ids))
        .values(is_read=True, read_at=now)
    )
    db.commit()
    return len(ids)
