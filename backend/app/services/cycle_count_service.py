"""Inventory Cycle Counting service (G-14).

Guarantees:
- Physical count entry NEVER mutates InventoryBalance or StockLedgerEntry directly.
- Authoritative `system_on_hand_snapshot` is captured server-side when counting starts
  and is NEVER silently refreshed afterward.
- Blind count mode hides `system_on_hand_snapshot` and `variance_qty` from `warehouse_staff`
  while status is IN_PROGRESS.
- Non-zero variances are reconciled strictly by creating and linking G-07
  `StockAdjustmentRequest` rows (`reason_code="CYCLE_COUNT"`).
- Session completion (`COMPLETED`) is strictly blocked while any non-zero variance line
  lacks an `APPROVED` G-07 adjustment request.
- G-05 audit events are written atomically inside the same database transaction (`commit=False`).
"""

from datetime import datetime, timezone
from decimal import Decimal
import math
import secrets
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    CycleCountLine,
    CycleCountSession,
    InventoryBalance,
    Product,
    StockAdjustmentRequest,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.cycle_counts import (
    CycleCountCreateIn,
    CycleCountDetailOut,
    CycleCountLineOut,
    CycleCountRefProduct,
    CycleCountRefUser,
    CycleCountRefWarehouse,
    CycleCountSummaryOut,
    PaginatedCycleCountsOut,
    ReconcileResultOut,
)
from app.schemas.stock_adjustment_requests import AdjustmentRequestCreateIn
from app.services.audit_service import record_audit_event
from app.services.inventory_service import (
    InventoryConflictError,
    InventoryForbiddenError,
    InventoryNotFoundError,
    InventoryValidationError,
    Q4,
    ZERO,
    _fmt,
    _is_postgres,
    _validate_discrete_quantity,
    _validate_warehouse_scope,
)
from app.services.stock_adjustment_approval_service import create_adjustment_request

MANAGER_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _gen_session_number(now: datetime) -> str:
    return f"CC-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _user_ref(user: User | None) -> CycleCountRefUser | None:
    if user is None:
        return None
    return CycleCountRefUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )


def _compute_stats(lines: list[CycleCountLine]) -> tuple[int, int, int, int]:
    total = len(lines)
    counted = sum(1 for ln in lines if ln.counted_qty is not None)
    discrepancies = sum(
        1 for ln in lines if ln.variance_qty is not None and Decimal(ln.variance_qty) != ZERO
    )
    unresolved = sum(
        1
        for ln in lines
        if ln.variance_qty is not None
        and Decimal(ln.variance_qty) != ZERO
        and (ln.adjustment_request is None or ln.adjustment_request.status != "APPROVED")
    )
    return total, counted, discrepancies, unresolved


def _should_mask_blind(session: CycleCountSession, actor: User) -> bool:
    return (
        bool(session.blind_count)
        and session.status == "IN_PROGRESS"
        and actor.role == UserRole.WAREHOUSE_STAFF.value
    )


def _to_summary(session: CycleCountSession) -> CycleCountSummaryOut:
    total, counted, discrepancies, unresolved = _compute_stats(session.lines)
    return CycleCountSummaryOut(
        id=session.id,
        company_id=session.company_id,
        session_number=session.session_number,
        name=session.name,
        description=session.description,
        warehouse=CycleCountRefWarehouse(
            id=session.warehouse.id,
            code=session.warehouse.code,
            name=session.warehouse.name,
        ),
        scope_type=session.scope_type,
        blind_count=session.blind_count,
        status=session.status,
        assigned_counter=_user_ref(session.assigned_counter),
        created_by=_user_ref(session.created_by),  # type: ignore[arg-type]
        total_lines=total,
        counted_lines=counted,
        discrepancy_lines=discrepancies,
        unresolved_lines=unresolved,
        started_at=session.started_at,
        submitted_at=session.submitted_at,
        completed_at=session.completed_at,
        cancelled_at=session.cancelled_at,
        cancel_reason=session.cancel_reason,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def _to_detail(session: CycleCountSession, actor: User) -> CycleCountDetailOut:
    mask_blind = _should_mask_blind(session, actor)
    summary = _to_summary(session)
    line_outs: list[CycleCountLineOut] = []
    for ln in sorted(session.lines, key=lambda x: x.product.sku):
        line_outs.append(
            CycleCountLineOut(
                id=ln.id,
                product=CycleCountRefProduct(
                    id=ln.product.id,
                    sku=ln.product.sku,
                    name=ln.product.name,
                    unit_of_measure=ln.product.unit_of_measure,
                ),
                uom=ln.uom,
                system_on_hand_snapshot=None if mask_blind else (_fmt(ln.system_on_hand_snapshot) if ln.system_on_hand_snapshot is not None else None),
                snapshot_at=None if mask_blind else ln.snapshot_at,
                counted_qty=_fmt(ln.counted_qty) if ln.counted_qty is not None else None,
                variance_qty=None if mask_blind else (_fmt(ln.variance_qty) if ln.variance_qty is not None else None),
                counted_by=_user_ref(ln.counted_by),
                counted_at=ln.counted_at,
                notes=ln.notes,
                adjustment_request_id=ln.adjustment_request_id,
                adjustment_request_status=ln.adjustment_request.status if ln.adjustment_request else None,
                adjustment_request_number=ln.adjustment_request.request_number if ln.adjustment_request else None,
            )
        )
    return CycleCountDetailOut(**summary.model_dump(), lines=line_outs)


def _detail_stmt(session_id: uuid.UUID):
    return (
        select(CycleCountSession)
        .options(
            joinedload(CycleCountSession.warehouse),
            joinedload(CycleCountSession.created_by),
            joinedload(CycleCountSession.assigned_counter),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.product),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.counted_by),
            selectinload(CycleCountSession.lines).joinedload(CycleCountLine.adjustment_request),
        )
        .where(CycleCountSession.id == session_id)
    )


def _lock_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountSession:
    stmt = select(CycleCountSession).where(CycleCountSession.id == session_id)
    if company_id is not None:
        stmt = stmt.where(CycleCountSession.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Cycle count session not found.")
        stmt = stmt.where(CycleCountSession.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    session = db.execute(stmt).scalar_one_or_none()
    if session is None:
        raise InventoryNotFoundError("Cycle count session not found.")
    return session


def create_cycle_count_session(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID,
    payload: CycleCountCreateIn,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountDetailOut:
    if actor.role not in MANAGER_ROLES:
        raise InventoryForbiddenError("Only managers or administrators can create cycle count sessions.")

    _validate_warehouse_scope(warehouse_id=payload.warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
    warehouse = db.execute(
        select(Warehouse).where(
            Warehouse.id == payload.warehouse_id,
            Warehouse.company_id == company_id,
            Warehouse.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if warehouse is None:
        raise InventoryNotFoundError("Active warehouse not found for this company.")

    if payload.assigned_counter_id is not None:
        counter = db.execute(
            select(User).where(
                User.id == payload.assigned_counter_id,
                User.company_id == company_id,
                User.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if counter is None:
            raise InventoryValidationError("Assigned counter must be an active user in the same company.")

    if payload.scope_type == "FULL_WAREHOUSE":
        products = list(
            db.scalars(
                select(Product)
                .where(Product.company_id == company_id, Product.is_active.is_(True))
                .order_by(Product.sku.asc())
            ).all()
        )
        if not products:
            raise InventoryValidationError("No active products found to include in full warehouse count.")
    else:
        unique_ids = list(dict.fromkeys(payload.product_ids))
        if not unique_ids:
            raise InventoryValidationError("Select at least one product for a selected-product count.")
        products = list(
            db.scalars(
                select(Product).where(
                    Product.company_id == company_id,
                    Product.id.in_(unique_ids),
                    Product.is_active.is_(True),
                )
            ).all()
        )
        if len(products) != len(unique_ids):
            raise InventoryValidationError("One or more selected products are invalid or belong to another company.")

    now = _utc_now()
    session_number = _gen_session_number(now)
    session = CycleCountSession(
        company_id=company_id,
        warehouse_id=warehouse.id,
        session_number=session_number,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description and payload.description.strip() else None,
        scope_type=payload.scope_type,
        blind_count=payload.blind_count,
        status="DRAFT",
        assigned_counter_id=payload.assigned_counter_id,
        created_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(session)
        db.flush()
        for prod in products:
            db.add(
                CycleCountLine(
                    session_id=session.id,
                    company_id=company_id,
                    product_id=prod.id,
                    uom=prod.unit_of_measure,
                )
            )
        record_audit_event(
            db,
            action="cycle_count.created",
            entity_type="cycle_count_session",
            entity_id=session.id,
            entity_label=session_number,
            actor=actor,
            company_id=company_id,
            warehouse_id=warehouse.id,
            changes={"after": {"status": "DRAFT", "scope_type": session.scope_type, "blind_count": session.blind_count}},
            metadata={"session_number": session_number, "line_count": len(products)},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InventoryConflictError("Could not create cycle count session due to a conflict.") from exc

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)


def list_cycle_count_sessions(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    status_filter: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedCycleCountsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    filters = []
    if company_id is not None:
        filters.append(CycleCountSession.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedCycleCountsOut(items=[], total=0, page=page, page_size=page_size, total_pages=0)
        filters.append(CycleCountSession.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
        filters.append(CycleCountSession.warehouse_id == warehouse_id)
    if status_filter and status_filter.strip() and status_filter.upper() != "ALL":
        filters.append(CycleCountSession.status == status_filter.strip().upper())
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(
            or_(
                CycleCountSession.session_number.ilike(pat),
                CycleCountSession.name.ilike(pat),
            )
        )

    base = select(CycleCountSession)
    if filters:
        base = base.where(*filters)

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows = list(
        db.scalars(
            base.options(
                joinedload(CycleCountSession.warehouse),
                joinedload(CycleCountSession.created_by),
                joinedload(CycleCountSession.assigned_counter),
                selectinload(CycleCountSession.lines).joinedload(CycleCountLine.adjustment_request),
            )
            .order_by(CycleCountSession.created_at.desc(), CycleCountSession.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedCycleCountsOut(
        items=[_to_summary(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_cycle_count_detail(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountDetailOut:
    stmt = _detail_stmt(session_id)
    if company_id is not None:
        stmt = stmt.where(CycleCountSession.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Cycle count session not found.")
        stmt = stmt.where(CycleCountSession.warehouse_id.in_(allowed_warehouse_ids))
    session = db.execute(stmt).unique().scalar_one_or_none()
    if session is None:
        raise InventoryNotFoundError("Cycle count session not found.")
    return _to_detail(session, actor)


def start_cycle_count_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountDetailOut:
    if actor.role not in MANAGER_ROLES:
        raise InventoryForbiddenError("Only managers or administrators can start a cycle count session.")

    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status != "DRAFT":
        raise InventoryConflictError(f"Only DRAFT sessions can be started (current: '{session.status}').")

    lines = list(
        db.scalars(
            select(CycleCountLine).where(CycleCountLine.session_id == session.id)
        ).all()
    )
    if not lines:
        raise InventoryConflictError("Cannot start a cycle count session with no products.")

    now = _utc_now()
    # Read authoritative system balances into snapshot columns (NEVER mutates inventory).
    balances = {
        b.product_id: Decimal(b.on_hand_qty).quantize(Q4)
        for b in db.scalars(
            select(InventoryBalance).where(
                InventoryBalance.company_id == session.company_id,
                InventoryBalance.warehouse_id == session.warehouse_id,
                InventoryBalance.product_id.in_([ln.product_id for ln in lines]),
            )
        ).all()
    }
    for ln in lines:
        ln.system_on_hand_snapshot = balances.get(ln.product_id, ZERO)
        ln.snapshot_at = now
        db.add(ln)

    session.status = "IN_PROGRESS"
    session.started_at = now
    session.updated_at = now
    db.add(session)

    record_audit_event(
        db,
        action="cycle_count.started",
        entity_type="cycle_count_session",
        entity_id=session.id,
        entity_label=session.session_number,
        actor=actor,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "IN_PROGRESS"}},
        metadata={"session_number": session.session_number, "snapshot_lines": len(lines)},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)


def record_cycle_count_entry(
    db: Session,
    *,
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    counted_qty: Decimal,
    notes: str | None = None,
) -> CycleCountDetailOut:
    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status != "IN_PROGRESS":
        raise InventoryConflictError(f"Counts can only be recorded while IN_PROGRESS (current: '{session.status}').")

    line = db.execute(
        select(CycleCountLine).where(
            CycleCountLine.id == line_id,
            CycleCountLine.session_id == session.id,
        )
    ).scalar_one_or_none()
    if line is None:
        raise InventoryNotFoundError("Cycle count line not found.")

    if actor.role == UserRole.WAREHOUSE_STAFF.value:
        if session.assigned_counter_id is not None and session.assigned_counter_id != actor.id:
            raise InventoryForbiddenError("This cycle count session is assigned to another counter.")
        if line.counted_by_id is not None and line.counted_by_id != actor.id:
            raise InventoryForbiddenError("You cannot overwrite another counter's entry.")

    qty = counted_qty.quantize(Q4)
    if qty < ZERO:
        raise InventoryValidationError("Counted quantity cannot be negative.")
    _validate_discrete_quantity(qty, line.uom)

    snapshot = Decimal(line.system_on_hand_snapshot or ZERO).quantize(Q4)
    variance = (qty - snapshot).quantize(Q4)
    now = _utc_now()

    prev_counted = _fmt(line.counted_qty) if line.counted_qty is not None else None
    line.counted_qty = qty
    line.variance_qty = variance
    line.counted_by_id = actor.id
    line.counted_at = now
    if notes is not None:
        line.notes = notes.strip() if notes.strip() else None
    db.add(line)

    record_audit_event(
        db,
        action="cycle_count.entry_recorded",
        entity_type="cycle_count_line",
        entity_id=line.id,
        entity_label=session.session_number,
        actor=actor,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        changes={
            "before": {"counted_qty": prev_counted},
            "after": {"counted_qty": _fmt(qty)},
        },
        metadata={"session_id": str(session.id), "product_id": str(line.product_id)},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)


def submit_cycle_count_for_review(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountDetailOut:
    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status != "IN_PROGRESS":
        raise InventoryConflictError(f"Only IN_PROGRESS sessions can be submitted (current: '{session.status}').")

    lines = list(db.scalars(select(CycleCountLine).where(CycleCountLine.session_id == session.id)).all())
    uncounted = [ln for ln in lines if ln.counted_qty is None]
    if uncounted:
        raise InventoryConflictError(f"{len(uncounted)} product line(s) have not been counted yet.")

    now = _utc_now()
    session.status = "PENDING_REVIEW"
    session.submitted_at = now
    session.updated_at = now
    db.add(session)

    record_audit_event(
        db,
        action="cycle_count.submitted",
        entity_type="cycle_count_session",
        entity_id=session.id,
        entity_label=session.session_number,
        actor=actor,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        changes={"before": {"status": "IN_PROGRESS"}, "after": {"status": "PENDING_REVIEW"}},
        metadata={"session_number": session.session_number, "line_count": len(lines)},
        commit=False,
    )
    from app.services.notification_service import create_notification
    create_notification(
        db,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        event_type="CYCLE_COUNT_PENDING",
        severity="WARNING",
        title=f"Cycle count ready for review: {session.session_number}",
        message=f"{len(lines)} product line(s) submitted for variance review.",
        entity_type="cycle_count_session",
        entity_id=session.id,
        dedupe_key=f"cc_pending:{session.id}",
    )
    db.commit()

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)


def reconcile_cycle_count_via_g07(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> ReconcileResultOut:
    """Create & link G-07 StockAdjustmentRequest rows for every non-zero unlinked variance line."""
    if actor.role not in MANAGER_ROLES:
        raise InventoryForbiddenError("Only managers or administrators can submit variances for G-07 approval.")

    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status != "PENDING_REVIEW":
        raise InventoryConflictError(
            f"Variances can only be submitted while PENDING_REVIEW (current: '{session.status}')."
        )

    lines = list(
        db.scalars(
            select(CycleCountLine)
            .where(CycleCountLine.session_id == session.id)
            .order_by(CycleCountLine.product_id.asc())
        ).all()
    )
    created_count = 0
    zero_count = 0
    linked_count = 0

    for ln in lines:
        var = Decimal(ln.variance_qty or ZERO).quantize(Q4)
        if var == ZERO:
            zero_count += 1
            continue
        if ln.adjustment_request_id is not None:
            linked_count += 1
            continue

        adj_type = "INCREASE" if var > ZERO else "DECREASE"
        qty = abs(var)
        req_out = create_adjustment_request(
            db,
            actor=actor,
            company_id=session.company_id,
            payload=AdjustmentRequestCreateIn(
                warehouse_id=session.warehouse_id,
                product_id=ln.product_id,
                adjustment_type=adj_type,
                quantity=qty,
                reason_code="CYCLE_COUNT",
                notes=f"Cycle Count {session.session_number} (snapshot={_fmt(ln.system_on_hand_snapshot)}, counted={_fmt(ln.counted_qty)}, variance={_fmt(var)})",
            ),
            allowed_warehouse_ids=allowed_warehouse_ids,
        )
        ln.adjustment_request_id = req_out.id
        db.add(ln)
        record_audit_event(
            db,
            action="cycle_count.adjustment_linked",
            entity_type="cycle_count_line",
            entity_id=ln.id,
            entity_label=session.session_number,
            actor=actor,
            company_id=session.company_id,
            warehouse_id=session.warehouse_id,
            metadata={
                "session_id": str(session.id),
                "adjustment_request_id": str(req_out.id),
                "adjustment_request_number": req_out.request_number,
                "variance_qty": _fmt(var),
            },
            commit=False,
        )
        db.commit()
        created_count += 1

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return ReconcileResultOut(
        session_id=session.id,
        created_requests_count=created_count,
        skipped_zero_variance_count=zero_count,
        already_linked_count=linked_count,
        session=_to_detail(loaded, actor),
    )


def complete_cycle_count_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> CycleCountDetailOut:
    if actor.role not in MANAGER_ROLES:
        raise InventoryForbiddenError("Only managers or administrators can complete a cycle count session.")

    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status != "PENDING_REVIEW":
        raise InventoryConflictError(f"Only PENDING_REVIEW sessions can be completed (current: '{session.status}').")

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    _, _, _, unresolved = _compute_stats(loaded.lines)
    if unresolved > 0:
        raise InventoryConflictError(
            f"Cannot complete session: {unresolved} discrepancy line(s) still have unresolved or unapproved G-07 adjustment requests."
        )

    now = _utc_now()
    session.status = "COMPLETED"
    session.completed_at = now
    session.updated_at = now
    db.add(session)

    record_audit_event(
        db,
        action="cycle_count.completed",
        entity_type="cycle_count_session",
        entity_id=session.id,
        entity_label=session.session_number,
        actor=actor,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        changes={"before": {"status": "PENDING_REVIEW"}, "after": {"status": "COMPLETED"}},
        metadata={"session_number": session.session_number},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)


def cancel_cycle_count_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
) -> CycleCountDetailOut:
    if actor.role not in MANAGER_ROLES:
        raise InventoryForbiddenError("Only managers or administrators can cancel a cycle count session.")

    session = _lock_session(db, session_id=session_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if session.status in ("COMPLETED", "CANCELLED"):
        raise InventoryConflictError(f"Cannot cancel a session in '{session.status}' status.")

    prev = session.status
    now = _utc_now()
    session.status = "CANCELLED"
    session.cancelled_at = now
    session.cancel_reason = reason.strip()
    session.updated_at = now
    db.add(session)

    record_audit_event(
        db,
        action="cycle_count.cancelled",
        entity_type="cycle_count_session",
        entity_id=session.id,
        entity_label=session.session_number,
        actor=actor,
        company_id=session.company_id,
        warehouse_id=session.warehouse_id,
        changes={"before": {"status": prev}, "after": {"status": "CANCELLED"}},
        metadata={"session_number": session.session_number, "reason": session.cancel_reason},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(session.id)).unique().scalar_one()
    return _to_detail(loaded, actor)
