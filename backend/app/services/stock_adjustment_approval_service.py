"""Controlled Stock Adjustment Approval workflow service (G-07).

Guarantees:
- Submitting a request NEVER mutates InventoryBalance or StockLedgerEntry.
- Only atomic approval by an authorized non-requester creates the posted StockAdjustment,
  updates InventoryBalance, writes the immutable StockLedgerEntry, marks the request APPROVED,
  and emits the G-05 audit event in ONE database transaction.
- Self-approval is strictly blocked (HTTP 403).
- Stale requests (on_hand changed since request submission) are rejected with HTTP 409 without
  creating a ledger entry, preserving the request.
- Concurrent approval attempts are serialized by row locking and protected by unique
  `stock_adjustment_requests.ledger_entry_id` and `stock_ledger.idempotency_key`.
"""

from datetime import datetime, timezone
from decimal import Decimal
import math
import secrets
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import (
    InventoryBalance,
    Product,
    StockAdjustment,
    StockAdjustmentLine,
    StockAdjustmentRequest,
    StockLedgerEntry,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.stock_adjustment_requests import (
    AdjustmentRequestCreateIn,
    AdjustmentRequestOut,
    AdjustmentRequestRefProduct,
    AdjustmentRequestRefUser,
    AdjustmentRequestRefWarehouse,
    PaginatedAdjustmentRequestsOut,
)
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
    _load_active_entities_for_write,
    _lock_balance_row,
    _validate_discrete_quantity,
    _validate_warehouse_scope,
)

APPROVER_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _generate_request_number(now: datetime) -> str:
    return f"SAR-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _to_user_ref(user: User) -> AdjustmentRequestRefUser:
    return AdjustmentRequestRefUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )


def _to_out(req: StockAdjustmentRequest, *, replayed: bool = False) -> AdjustmentRequestOut:
    return AdjustmentRequestOut(
        id=req.id,
        company_id=req.company_id,
        request_number=req.request_number,
        warehouse=AdjustmentRequestRefWarehouse(
            id=req.warehouse.id,
            code=req.warehouse.code,
            name=req.warehouse.name,
        ),
        product=AdjustmentRequestRefProduct(
            id=req.product.id,
            sku=req.product.sku,
            name=req.product.name,
            unit_of_measure=req.product.unit_of_measure,
        ),
        adjustment_type=req.adjustment_type,
        quantity=_fmt(req.quantity),
        quantity_delta=_fmt(req.quantity_delta),
        system_on_hand_at_request=_fmt(req.system_on_hand_at_request),
        system_reserved_at_request=_fmt(req.system_reserved_at_request),
        expected_on_hand_after=_fmt(req.expected_on_hand_after),
        reason_code=req.reason_code,
        notes=req.notes,
        status=req.status,
        requested_by=_to_user_ref(req.requested_by),
        submitted_at=req.submitted_at,
        reviewed_by=_to_user_ref(req.reviewed_by) if req.reviewed_by else None,
        reviewed_at=req.reviewed_at,
        decision_notes=req.decision_notes,
        stock_adjustment_id=req.stock_adjustment_id,
        ledger_entry_id=req.ledger_entry_id,
        created_at=req.created_at,
        updated_at=req.updated_at,
        replayed=replayed,
    )


def _detail_stmt(request_id: uuid.UUID):
    return (
        select(StockAdjustmentRequest)
        .options(
            joinedload(StockAdjustmentRequest.warehouse),
            joinedload(StockAdjustmentRequest.product),
            joinedload(StockAdjustmentRequest.requested_by),
            joinedload(StockAdjustmentRequest.reviewed_by),
        )
        .where(StockAdjustmentRequest.id == request_id)
    )


def _lock_request_row(
    db: Session,
    *,
    request_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> StockAdjustmentRequest:
    stmt = select(StockAdjustmentRequest).where(StockAdjustmentRequest.id == request_id)
    if company_id is not None:
        stmt = stmt.where(StockAdjustmentRequest.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Adjustment request not found.")
        stmt = stmt.where(StockAdjustmentRequest.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()

    req = db.execute(stmt).scalar_one_or_none()
    if req is None:
        raise InventoryNotFoundError("Adjustment request not found.")
    return req


def create_adjustment_request(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID,
    payload: AdjustmentRequestCreateIn,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> AdjustmentRequestOut:
    _company, warehouse, product = _load_active_entities_for_write(
        db,
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        product_id=payload.product_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    qty = payload.quantity.quantize(Q4)
    if qty <= ZERO:
        raise InventoryValidationError("Adjustment quantity must be greater than zero.")
    _validate_discrete_quantity(qty, product.unit_of_measure)

    qty_delta = qty if payload.adjustment_type == "INCREASE" else -qty

    # Read authoritative system balance without mutating it.
    balance = db.execute(
        select(InventoryBalance).where(
            InventoryBalance.company_id == company_id,
            InventoryBalance.warehouse_id == warehouse.id,
            InventoryBalance.product_id == product.id,
        )
    ).scalar_one_or_none()
    current_on_hand = Decimal(balance.on_hand_qty).quantize(Q4) if balance else ZERO
    current_reserved = Decimal(balance.reserved_qty).quantize(Q4) if balance else ZERO
    expected_after = (current_on_hand + qty_delta).quantize(Q4)

    if expected_after < ZERO:
        raise InventoryConflictError(
            f"Requested decrease exceeds current on-hand stock ({_fmt(current_on_hand)})."
        )
    if expected_after < current_reserved:
        available = (current_on_hand - current_reserved).quantize(Q4)
        raise InventoryConflictError(
            f"Requested decrease exceeds available stock ({_fmt(available)} available; {_fmt(current_reserved)} reserved)."
        )

    now = _utc_now()
    req_number = _generate_request_number(now)
    req = StockAdjustmentRequest(
        company_id=company_id,
        warehouse_id=warehouse.id,
        product_id=product.id,
        request_number=req_number,
        adjustment_type=payload.adjustment_type,
        quantity=qty,
        quantity_delta=qty_delta,
        system_on_hand_at_request=current_on_hand,
        system_reserved_at_request=current_reserved,
        expected_on_hand_after=expected_after,
        reason_code=payload.reason_code,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        status="PENDING_APPROVAL",
        requested_by_id=actor.id,
        submitted_at=now,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(req)
        db.flush()
        record_audit_event(
            db,
            action="adjustment_request.submitted",
            entity_type="stock_adjustment_request",
            entity_id=req.id,
            entity_label=req.request_number,
            actor=actor,
            company_id=company_id,
            warehouse_id=warehouse.id,
            changes={
                "after": {
                    "status": req.status,
                    "adjustment_type": req.adjustment_type,
                    "quantity_delta": _fmt(qty_delta),
                    "system_on_hand_at_request": _fmt(current_on_hand),
                    "expected_on_hand_after": _fmt(expected_after),
                }
            },
            metadata={
                "request_number": req.request_number,
                "product_sku": product.sku,
                "reason_code": req.reason_code,
            },
            commit=False,
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            company_id=company_id,
            warehouse_id=warehouse.id,
            event_type="ADJUSTMENT_PENDING",
            severity="WARNING",
            title=f"Adjustment approval required: {req.request_number}",
            message=f"{product.sku} ({req.adjustment_type} {_fmt(qty_delta)}) submitted for approval.",
            entity_type="stock_adjustment_request",
            entity_id=req.id,
            dedupe_key=f"adj_pending:{req.id}",
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InventoryConflictError("Could not submit adjustment request due to a conflict. Please retry.") from exc

    loaded = db.execute(_detail_stmt(req.id)).unique().scalar_one()
    return _to_out(loaded)


def list_adjustment_requests(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    status_filter: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    reason_code: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedAdjustmentRequestsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    filters = []
    if company_id is not None:
        filters.append(StockAdjustmentRequest.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedAdjustmentRequestsOut(
                items=[], total=0, page=page, page_size=page_size, total_pages=0
            )
        filters.append(StockAdjustmentRequest.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id, allowed_warehouse_ids)
        filters.append(StockAdjustmentRequest.warehouse_id == warehouse_id)
    if product_id is not None:
        filters.append(StockAdjustmentRequest.product_id == product_id)
    if status_filter and status_filter.strip() and status_filter.upper() != "ALL":
        filters.append(StockAdjustmentRequest.status == status_filter.strip().upper())
    if reason_code and reason_code.strip() and reason_code.upper() != "ALL":
        filters.append(StockAdjustmentRequest.reason_code == reason_code.strip().upper())

    base_stmt = (
        select(StockAdjustmentRequest)
        .join(Product, Product.id == StockAdjustmentRequest.product_id)
        .join(Warehouse, Warehouse.id == StockAdjustmentRequest.warehouse_id)
    )
    if filters:
        base_stmt = base_stmt.where(*filters)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                StockAdjustmentRequest.request_number.ilike(pat),
                Product.sku.ilike(pat),
                Product.name.ilike(pat),
                Warehouse.name.ilike(pat),
                Warehouse.code.ilike(pat),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows_stmt = (
        base_stmt.options(
            joinedload(StockAdjustmentRequest.warehouse),
            joinedload(StockAdjustmentRequest.product),
            joinedload(StockAdjustmentRequest.requested_by),
            joinedload(StockAdjustmentRequest.reviewed_by),
        )
        .order_by(StockAdjustmentRequest.submitted_at.desc(), StockAdjustmentRequest.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = list(db.scalars(rows_stmt).unique().all())
    return PaginatedAdjustmentRequestsOut(
        items=[_to_out(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_adjustment_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> AdjustmentRequestOut:
    stmt = _detail_stmt(request_id)
    if company_id is not None:
        stmt = stmt.where(StockAdjustmentRequest.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Adjustment request not found.")
        stmt = stmt.where(StockAdjustmentRequest.warehouse_id.in_(allowed_warehouse_ids))
    req = db.execute(stmt).unique().scalar_one_or_none()
    if req is None:
        raise InventoryNotFoundError("Adjustment request not found.")
    return _to_out(req)


def approve_adjustment_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    decision_notes: str | None = None,
) -> AdjustmentRequestOut:
    if actor.role not in APPROVER_ROLES:
        raise InventoryForbiddenError("You do not have permission to approve stock adjustment requests.")

    req = _lock_request_row(
        db,
        request_id=request_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    # Idempotent replay if already approved
    if req.status == "APPROVED":
        loaded = db.execute(_detail_stmt(req.id)).unique().scalar_one()
        return _to_out(loaded, replayed=True)

    if req.status != "PENDING_APPROVAL":
        raise InventoryConflictError(f"Only pending requests can be approved (current status: '{req.status}').")

    # Enforce strict no self-approval rule on backend
    if req.requested_by_id == actor.id:
        raise InventoryForbiddenError("You cannot approve your own stock adjustment request.")

    # Lock authoritative inventory balance row and revalidate staleness + negative/reserved stock
    balance = _lock_balance_row(
        db,
        company_id=req.company_id,
        warehouse_id=req.warehouse_id,
        product_id=req.product_id,
    )
    current_on_hand = Decimal(balance.on_hand_qty).quantize(Q4)
    current_reserved = Decimal(balance.reserved_qty).quantize(Q4)
    snapshot_on_hand = Decimal(req.system_on_hand_at_request).quantize(Q4)

    if current_on_hand != snapshot_on_hand:
        raise InventoryConflictError(
            f"Stale adjustment request: system on-hand changed from {_fmt(snapshot_on_hand)} to {_fmt(current_on_hand)} "
            "since this request was submitted. Reject or cancel this request and submit a new one."
        )

    qty_delta = Decimal(req.quantity_delta).quantize(Q4)
    new_on_hand = (current_on_hand + qty_delta).quantize(Q4)
    if new_on_hand < ZERO:
        raise InventoryConflictError(
            f"Cannot approve: resulting on-hand stock would be negative ({_fmt(new_on_hand)})."
        )
    if new_on_hand < current_reserved:
        available = (current_on_hand - current_reserved).quantize(Q4)
        raise InventoryConflictError(
            f"Cannot approve: reserved quantity is {_fmt(current_reserved)} and available is {_fmt(available)}."
        )

    now = _utc_now()
    adj_number = f"ADJ-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    idem_key = f"sar:{req.id}"
    movement_type = "ADJUSTMENT_IN" if req.adjustment_type == "INCREASE" else "ADJUSTMENT_OUT"

    try:
        adjustment = StockAdjustment(
            company_id=req.company_id,
            warehouse_id=req.warehouse_id,
            adjustment_number=adj_number,
            adjustment_type="ADJUSTMENT",
            status="POSTED",
            reason_code=req.reason_code,
            remarks=req.notes or f"Approved adjustment request {req.request_number}",
            transaction_date=now,
            posted_at=now,
            created_by_id=req.requested_by_id,
            posted_by_id=actor.id,
            idempotency_key=idem_key,
            created_at=now,
            updated_at=now,
        )
        db.add(adjustment)
        db.flush()

        db.add(
            StockAdjustmentLine(
                adjustment_id=adjustment.id,
                company_id=req.company_id,
                product_id=req.product_id,
                quantity_delta=qty_delta,
            )
        )

        balance.on_hand_qty = new_on_hand
        balance.updated_at = now
        db.add(balance)

        ledger_entry = StockLedgerEntry(
            company_id=req.company_id,
            warehouse_id=req.warehouse_id,
            product_id=req.product_id,
            movement_type=movement_type,
            quantity_delta=qty_delta,
            previous_on_hand=current_on_hand,
            new_on_hand=new_on_hand,
            previous_reserved=current_reserved,
            new_reserved=current_reserved,
            reference_type="ADJUSTMENT",
            reference_id=adjustment.id,
            idempotency_key=idem_key,
            reason_code=req.reason_code,
            remarks=f"Approved request {req.request_number}"
            + (f" — {decision_notes.strip()}" if decision_notes and decision_notes.strip() else ""),
            transaction_date=now,
            created_by_id=actor.id,
            created_at=now,
        )
        db.add(ledger_entry)
        db.flush()
        from app.services.valuation_service import (
            _get_or_create_cost_balance,
            apply_incoming_cost,
            apply_outgoing_cost,
        )
        if qty_delta > ZERO:
            cb_adj = _get_or_create_cost_balance(
                db,
                company_id=req.company_id,
                warehouse_id=req.warehouse_id,
                product_id=req.product_id,
            )
            if cb_adj.is_valued and cb_adj.average_unit_cost is not None:
                apply_incoming_cost(
                    db,
                    company_id=req.company_id,
                    warehouse_id=req.warehouse_id,
                    product_id=req.product_id,
                    existing_qty=current_on_hand,
                    received_qty=qty_delta,
                    unit_cost=cb_adj.average_unit_cost,
                    movement_type="ADJUSTMENT_IN",
                    stock_ledger_entry_id=ledger_entry.id,
                    source_reference=req.request_number,
                    idempotency_key=f"val:adj:{req.id}",
                    actor=actor,
                )
        else:
            apply_outgoing_cost(
                db,
                company_id=req.company_id,
                warehouse_id=req.warehouse_id,
                product_id=req.product_id,
                new_qty=new_on_hand,
                issued_qty=abs(qty_delta),
                movement_type="ADJUSTMENT_OUT",
                stock_ledger_entry_id=ledger_entry.id,
                source_reference=req.request_number,
                idempotency_key=f"val:adj:{req.id}",
                actor=actor,
            )

        req.status = "APPROVED"
        req.reviewed_by_id = actor.id
        req.reviewed_at = now
        req.decision_notes = decision_notes.strip() if decision_notes and decision_notes.strip() else None
        req.stock_adjustment_id = adjustment.id
        req.ledger_entry_id = ledger_entry.id
        req.updated_at = now
        db.add(req)

        record_audit_event(
            db,
            action="adjustment_request.approved",
            entity_type="stock_adjustment_request",
            entity_id=req.id,
            entity_label=req.request_number,
            actor=actor,
            company_id=req.company_id,
            warehouse_id=req.warehouse_id,
            changes={
                "before": {"status": "PENDING_APPROVAL", "on_hand_qty": _fmt(current_on_hand)},
                "after": {"status": "APPROVED", "on_hand_qty": _fmt(new_on_hand)},
            },
            metadata={
                "request_number": req.request_number,
                "adjustment_number": adj_number,
                "ledger_entry_id": str(ledger_entry.id),
                "quantity_delta": _fmt(qty_delta),
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.execute(_detail_stmt(req.id)).unique().scalar_one_or_none()
        if existing is not None and existing.status == "APPROVED":
            return _to_out(existing, replayed=True)
        raise InventoryConflictError("Concurrent approval conflict detected. Please refresh and retry.") from exc

    loaded = db.execute(_detail_stmt(req.id)).unique().scalar_one()
    return _to_out(loaded)


def reject_adjustment_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
) -> AdjustmentRequestOut:
    if actor.role not in APPROVER_ROLES:
        raise InventoryForbiddenError("You do not have permission to reject stock adjustment requests.")

    req = _lock_request_row(
        db,
        request_id=request_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    if req.status != "PENDING_APPROVAL":
        raise InventoryConflictError(f"Only pending requests can be rejected (current status: '{req.status}').")

    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 3:
        raise InventoryValidationError("Rejection reason is required.")

    now = _utc_now()
    req.status = "REJECTED"
    req.reviewed_by_id = actor.id
    req.reviewed_at = now
    req.decision_notes = cleaned_reason
    req.updated_at = now
    db.add(req)

    record_audit_event(
        db,
        action="adjustment_request.rejected",
        entity_type="stock_adjustment_request",
        entity_id=req.id,
        entity_label=req.request_number,
        actor=actor,
        company_id=req.company_id,
        warehouse_id=req.warehouse_id,
        changes={"before": {"status": "PENDING_APPROVAL"}, "after": {"status": "REJECTED"}},
        metadata={"request_number": req.request_number, "reason": cleaned_reason},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(req.id)).unique().scalar_one()
    return _to_out(loaded)


def cancel_adjustment_request(
    db: Session,
    *,
    request_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str | None = None,
) -> AdjustmentRequestOut:
    req = _lock_request_row(
        db,
        request_id=request_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    if req.status != "PENDING_APPROVAL":
        raise InventoryConflictError(f"Only pending requests can be cancelled (current status: '{req.status}').")

    if req.requested_by_id != actor.id and actor.role not in APPROVER_ROLES:
        raise InventoryForbiddenError("You can only cancel your own pending adjustment requests.")

    now = _utc_now()
    req.status = "CANCELLED"
    req.reviewed_by_id = actor.id
    req.reviewed_at = now
    req.decision_notes = reason.strip() if reason and reason.strip() else "Cancelled."
    req.updated_at = now
    db.add(req)

    record_audit_event(
        db,
        action="adjustment_request.cancelled",
        entity_type="stock_adjustment_request",
        entity_id=req.id,
        entity_label=req.request_number,
        actor=actor,
        company_id=req.company_id,
        warehouse_id=req.warehouse_id,
        changes={"before": {"status": "PENDING_APPROVAL"}, "after": {"status": "CANCELLED"}},
        metadata={"request_number": req.request_number, "reason": req.decision_notes},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(req.id)).unique().scalar_one()
    return _to_out(loaded)
