import uuid
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.services.audit_service import record_audit_event
from app.models import (
    Company,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    StockTransfer,
    StockTransferDispatch,
    StockTransferDispatchLine,
    StockTransferHistory,
    StockTransferLine,
    StockTransferReceipt,
    StockTransferReceiptLine,
    StockTransferSequence,
    TRANSFER_ADMIN_ROLES,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.stock_transfers import (
    InTransitItemOut,
    PaginatedTransferResponse,
    StockTransferCreateIn,
    StockTransferDetailOut,
    StockTransferDispatchLineOut,
    StockTransferDispatchOut,
    StockTransferHistoryOut,
    StockTransferLineIn,
    StockTransferLineOut,
    StockTransferListItemOut,
    StockTransferReceiptLineOut,
    StockTransferReceiptOut,
    StockTransferUpdateIn,
    TRRefProductOut,
    TRRefUserOut,
    TRRefWarehouseOut,
    TransferApproveIn,
    TransferDispatchIn,
    TransferReceiptIn,
)
from app.services.company_settings_service import get_effective_company_defaults
from app.services.inventory_service import (
    _compute_fingerprint,
    _ensure_utc,
    _is_postgres,
    _lock_balance_row,
    _normalize_idempotency_key,
    _utc_now,
    _validate_discrete_quantity,
)

Q4 = Decimal("0.0001")
ZERO4 = Decimal("0.0000")


class TransferError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class TransferNotFoundError(TransferError):
    def __init__(self, message: str = "Stock transfer not found.") -> None:
        super().__init__(message, status_code=404)


class TransferConflictError(TransferError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


class TransferValidationError(TransferError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class TransferForbiddenError(TransferError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


def _fmt4(v: Decimal | None) -> str:
    return f"{Decimal(v if v is not None else ZERO4).quantize(Q4, rounding=ROUND_HALF_UP):.4f}"


def _user_ref(u: User | None) -> TRRefUserOut | None:
    if u is None:
        return None
    return TRRefUserOut(id=u.id, full_name=u.full_name, email=u.email)


def _wh_ref(w: Warehouse) -> TRRefWarehouseOut:
    return TRRefWarehouseOut(id=w.id, code=w.code, name=w.name)


def _prod_ref(p: Product) -> TRRefProductOut:
    return TRRefProductOut(id=p.id, sku=p.sku, name=p.name, unit_of_measure=p.unit_of_measure)


def _in_transit(ln: StockTransferLine) -> Decimal:
    return max(
        ZERO4,
        Decimal(ln.dispatched_qty) - Decimal(ln.received_accepted_qty) - Decimal(ln.received_rejected_qty),
    ).quantize(Q4, rounding=ROUND_HALF_UP)


def _outstanding_dispatch(ln: StockTransferLine) -> Decimal:
    return max(ZERO4, Decimal(ln.approved_qty) - Decimal(ln.dispatched_qty)).quantize(Q4, rounding=ROUND_HALF_UP)


def _next_seq(db: Session, company_id: uuid.UUID, *, kind: str) -> str:
    now = _utc_now()
    vals = {
        "company_id": company_id,
        "transfer_next_number": 1,
        "dispatch_next_number": 1,
        "receipt_next_number": 1,
        "updated_at": now,
    }
    if _is_postgres(db):
        stmt = pg_insert(StockTransferSequence).values(**vals).on_conflict_do_nothing(index_elements=["company_id"])
    else:
        stmt = sqlite_insert(StockTransferSequence).values(**vals).on_conflict_do_nothing(index_elements=["company_id"])
    db.execute(stmt)
    db.flush()

    lock_stmt = (
        select(StockTransferSequence)
        .where(StockTransferSequence.company_id == company_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lock_stmt = lock_stmt.with_for_update()
    seq = db.execute(lock_stmt).scalar_one()

    if kind == "TR":
        defaults = get_effective_company_defaults(db, company_id)
        n = seq.transfer_next_number
        seq.transfer_next_number = n + 1
        seq.updated_at = now
        db.flush()
        return f"{defaults.stock_transfer_prefix}-{n:06d}"
    if kind == "TRD":
        n = seq.dispatch_next_number
        seq.dispatch_next_number = n + 1
        seq.updated_at = now
        db.flush()
        return f"TRD-{n:06d}"
    n = seq.receipt_next_number
    seq.receipt_next_number = n + 1
    seq.updated_at = now
    db.flush()
    return f"TRR-{n:06d}"


def _append_history(
    db: Session,
    *,
    tr: StockTransfer,
    action: str,
    from_status: str | None,
    to_status: str,
    actor_id: uuid.UUID,
    remarks: str | None = None,
) -> None:
    db.add(
        StockTransferHistory(
            company_id=tr.company_id,
            transfer_id=tr.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            remarks=remarks.strip() if remarks else None,
            created_at=_utc_now(),
        )
    )


def _check_view_scope(tr: StockTransfer, allowed_warehouse_ids: list[uuid.UUID] | None) -> None:
    if allowed_warehouse_ids is None:
        return
    allowed = set(allowed_warehouse_ids)
    if tr.source_warehouse_id not in allowed and tr.destination_warehouse_id not in allowed:
        raise TransferNotFoundError("Stock transfer not found.")


def _validate_header_entities(
    db: Session,
    *,
    company_id: uuid.UUID,
    src_wh_id: uuid.UUID,
    dst_wh_id: uuid.UUID,
    transfer_date: date,
    expected_arrival_date: date | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> None:
    if src_wh_id == dst_wh_id:
        raise TransferValidationError("Source and destination warehouses must be different.")

    company = db.scalar(select(Company).where(Company.id == company_id))
    if company is None:
        raise TransferNotFoundError("Company not found.")
    if not company.is_active:
        raise TransferValidationError("Cannot create transfers for a deactivated company.")

    if allowed_warehouse_ids is not None:
        allowed = set(allowed_warehouse_ids)
        if src_wh_id not in allowed and dst_wh_id not in allowed:
            raise TransferNotFoundError("Warehouse not found or not assigned.")

    src = db.scalar(select(Warehouse).where(Warehouse.id == src_wh_id, Warehouse.company_id == company_id))
    dst = db.scalar(select(Warehouse).where(Warehouse.id == dst_wh_id, Warehouse.company_id == company_id))
    if src is None or dst is None:
        raise TransferNotFoundError("Source or destination warehouse not found in this company.")
    if not src.is_active:
        raise TransferValidationError(f"Source warehouse '{src.code}' is inactive.")
    if not dst.is_active:
        raise TransferValidationError(f"Destination warehouse '{dst.code}' is inactive.")

    if expected_arrival_date is not None and expected_arrival_date < transfer_date:
        raise TransferValidationError("Expected arrival date cannot be earlier than transfer date.")


def _prepare_lines(db: Session, *, company_id: uuid.UUID, line_inputs: list[StockTransferLineIn]) -> list[dict]:
    pids = [ln.product_id for ln in line_inputs]
    products = {p.id: p for p in db.scalars(select(Product).where(Product.company_id == company_id, Product.id.in_(pids))).all()}
    prepared: list[dict] = []
    for idx, ln in enumerate(line_inputs, start=1):
        prod = products.get(ln.product_id)
        if prod is None:
            raise TransferNotFoundError(f"Product {ln.product_id} was not found in this company.")
        if not prod.is_active:
            raise TransferValidationError(f"Product '{prod.sku}' is inactive and cannot be transferred.")
        req_qty = Decimal(ln.requested_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        try:
            _validate_discrete_quantity(req_qty, prod.unit_of_measure)
        except Exception as exc:
            raise TransferValidationError(str(exc)) from exc
        prepared.append({
            "line_number": idx,
            "product_id": prod.id,
            "uom": prod.unit_of_measure,
            "requested_qty": req_qty,
            "approved_qty": ZERO4,
            "dispatched_qty": ZERO4,
            "received_accepted_qty": ZERO4,
            "received_rejected_qty": ZERO4,
            "remarks": ln.remarks.strip() if ln.remarks else None,
        })
    return prepared


def _build_dispatch_out(d: StockTransferDispatch, *, transfer_number: str, replayed: bool = False) -> StockTransferDispatchOut:
    return StockTransferDispatchOut(
        id=d.id,
        transfer_id=d.transfer_id,
        transfer_number=transfer_number,
        dispatch_number=d.dispatch_number,
        dispatch_date=_ensure_utc(d.dispatch_date),
        dispatched_by=_user_ref(d.dispatched_by),  # type: ignore[arg-type]
        notes=d.notes,
        override_used=d.override_used,
        override_reason=d.override_reason,
        created_at=_ensure_utc(d.created_at),
        replayed=replayed,
        lines=[
            StockTransferDispatchLineOut(
                id=ln.id,
                transfer_line_id=ln.transfer_line_id,
                product=_prod_ref(ln.product),
                dispatched_qty=_fmt4(ln.dispatched_qty),
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in d.lines
        ],
    )


def _build_receipt_out(r: StockTransferReceipt, *, transfer_number: str, replayed: bool = False) -> StockTransferReceiptOut:
    return StockTransferReceiptOut(
        id=r.id,
        company_id=r.company_id,
        transfer_id=r.transfer_id,
        transfer_number=transfer_number,
        destination_warehouse=_wh_ref(r.destination_warehouse),
        receipt_number=r.receipt_number,
        receipt_date=_ensure_utc(r.receipt_date),
        received_by=_user_ref(r.received_by),  # type: ignore[arg-type]
        notes=r.notes,
        posted_at=_ensure_utc(r.posted_at),
        created_at=_ensure_utc(r.created_at),
        replayed=replayed,
        lines=[
            StockTransferReceiptLineOut(
                id=ln.id,
                transfer_line_id=ln.transfer_line_id,
                product=_prod_ref(ln.product),
                accepted_qty=_fmt4(ln.accepted_qty),
                rejected_qty=_fmt4(ln.rejected_qty),
                rejection_reason=ln.rejection_reason,
                remarks=ln.remarks,
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in r.lines
        ],
    )


def _build_list_item(tr: StockTransfer) -> StockTransferListItemOut:
    t_req = t_app = t_disp = t_rec = t_tr = ZERO4
    for ln in tr.lines:
        t_req += Decimal(ln.requested_qty)
        t_app += Decimal(ln.approved_qty)
        t_disp += Decimal(ln.dispatched_qty)
        t_rec += Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)
        t_tr += _in_transit(ln)
    return StockTransferListItemOut(
        id=tr.id,
        company_id=tr.company_id,
        transfer_number=tr.transfer_number,
        source_warehouse=_wh_ref(tr.source_warehouse),
        destination_warehouse=_wh_ref(tr.destination_warehouse),
        transfer_date=tr.transfer_date,
        expected_arrival_date=tr.expected_arrival_date,
        status=tr.status,  # type: ignore[arg-type]
        reason=tr.reason,
        total_requested_qty=_fmt4(t_req),
        total_approved_qty=_fmt4(t_app),
        total_dispatched_qty=_fmt4(t_disp),
        total_received_qty=_fmt4(t_rec),
        total_in_transit_qty=_fmt4(t_tr),
        line_count=len(tr.lines),
        created_by=_user_ref(tr.created_by),  # type: ignore[arg-type]
        approved_by=_user_ref(tr.approved_by),
        created_at=_ensure_utc(tr.created_at),
        updated_at=_ensure_utc(tr.updated_at),
    )


def _build_detail(tr: StockTransfer) -> StockTransferDetailOut:
    base = _build_list_item(tr)
    return StockTransferDetailOut(
        **base.model_dump(),
        notes=tr.notes,
        cancel_reason=tr.cancel_reason,
        submitted_by=_user_ref(tr.submitted_by),
        submitted_at=_ensure_utc(tr.submitted_at) if tr.submitted_at else None,
        approved_at=_ensure_utc(tr.approved_at) if tr.approved_at else None,
        dispatched_by=_user_ref(tr.dispatched_by),
        dispatched_at=_ensure_utc(tr.dispatched_at) if tr.dispatched_at else None,
        received_by=_user_ref(tr.received_by),
        received_at=_ensure_utc(tr.received_at) if tr.received_at else None,
        cancelled_by=_user_ref(tr.cancelled_by),
        cancelled_at=_ensure_utc(tr.cancelled_at) if tr.cancelled_at else None,
        lines=[
            StockTransferLineOut(
                id=ln.id,
                line_number=ln.line_number,
                product=_prod_ref(ln.product),
                uom=ln.uom,
                requested_qty=_fmt4(ln.requested_qty),
                approved_qty=_fmt4(ln.approved_qty),
                dispatched_qty=_fmt4(ln.dispatched_qty),
                received_accepted_qty=_fmt4(ln.received_accepted_qty),
                received_rejected_qty=_fmt4(ln.received_rejected_qty),
                outstanding_dispatch_qty=_fmt4(_outstanding_dispatch(ln)),
                in_transit_qty=_fmt4(_in_transit(ln)),
                remarks=ln.remarks,
            )
            for ln in tr.lines
        ],
        history=[
            StockTransferHistoryOut(
                id=h.id,
                action=h.action,
                from_status=h.from_status,
                to_status=h.to_status,
                actor=_user_ref(h.actor),  # type: ignore[arg-type]
                remarks=h.remarks,
                created_at=_ensure_utc(h.created_at),
            )
            for h in tr.history
        ],
        dispatches=[_build_dispatch_out(d, transfer_number=tr.transfer_number) for d in tr.dispatches],
        receipts=[_build_receipt_out(r, transfer_number=tr.transfer_number) for r in tr.receipts],
    )


def _detail_query(transfer_id: uuid.UUID):
    return (
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .options(
            joinedload(StockTransfer.source_warehouse),
            joinedload(StockTransfer.destination_warehouse),
            joinedload(StockTransfer.created_by),
            joinedload(StockTransfer.submitted_by),
            joinedload(StockTransfer.approved_by),
            joinedload(StockTransfer.dispatched_by),
            joinedload(StockTransfer.received_by),
            joinedload(StockTransfer.cancelled_by),
            selectinload(StockTransfer.lines).joinedload(StockTransferLine.product),
            selectinload(StockTransfer.history).joinedload(StockTransferHistory.actor),
            selectinload(StockTransfer.dispatches).options(
                joinedload(StockTransferDispatch.dispatched_by),
                selectinload(StockTransferDispatch.lines).joinedload(StockTransferDispatchLine.product),
            ),
            selectinload(StockTransfer.receipts).options(
                joinedload(StockTransferReceipt.destination_warehouse),
                joinedload(StockTransferReceipt.received_by),
                selectinload(StockTransferReceipt.lines).joinedload(StockTransferReceiptLine.product),
            ),
        )
    )


def _lock_transfer(db: Session, *, transfer_id: uuid.UUID, company_id: uuid.UUID | None) -> StockTransfer:
    stmt = select(StockTransfer).where(StockTransfer.id == transfer_id).execution_options(populate_existing=True)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    tr = db.execute(stmt).scalar_one_or_none()
    if tr is None:
        raise TransferNotFoundError("Stock transfer not found.")
    if company_id is not None and tr.company_id != company_id:
        raise TransferNotFoundError("Stock transfer not found.")
    return tr


def create_transfer(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: StockTransferCreateIn,
    actor: User,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> StockTransferDetailOut:
    _validate_header_entities(
        db,
        company_id=company_id,
        src_wh_id=payload.source_warehouse_id,
        dst_wh_id=payload.destination_warehouse_id,
        transfer_date=payload.transfer_date,
        expected_arrival_date=payload.expected_arrival_date,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    prepared = _prepare_lines(db, company_id=company_id, line_inputs=payload.lines)
    try:
        tr_num = _next_seq(db, company_id, kind="TR")
        now = _utc_now()
        tr = StockTransfer(
            company_id=company_id,
            source_warehouse_id=payload.source_warehouse_id,
            destination_warehouse_id=payload.destination_warehouse_id,
            transfer_number=tr_num,
            transfer_date=payload.transfer_date,
            expected_arrival_date=payload.expected_arrival_date,
            status="DRAFT",
            reason=payload.reason.strip() if payload.reason else None,
            notes=payload.notes.strip() if payload.notes else None,
            created_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(tr)
        db.flush()
        for ln in prepared:
            db.add(StockTransferLine(company_id=company_id, transfer_id=tr.id, **ln))
        _append_history(db, tr=tr, action="CREATED", from_status=None, to_status="DRAFT", actor_id=actor.id, remarks=f"Created draft transfer {tr_num}.")
        record_audit_event(
            db,
            action="stock_transfer.created",
            entity_type="stock_transfer",
            entity_id=tr.id,
            entity_label=tr.transfer_number,
            actor=actor,
            company_id=tr.company_id,
            warehouse_id=tr.source_warehouse_id,
            changes={"after": {"status": tr.status}},
            metadata={
                "transfer_number": tr.transfer_number,
                "source_warehouse_id": str(tr.source_warehouse_id),
                "destination_warehouse_id": str(tr.destination_warehouse_id),
                "line_count": len(prepared),
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise TransferConflictError("Could not create transfer due to a constraint conflict.") from exc
    return _build_detail(db.execute(_detail_query(tr.id)).unique().scalar_one())


def update_draft_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    payload: StockTransferUpdateIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> StockTransferDetailOut:
    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    _check_view_scope(tr, allowed_warehouse_ids)
    if tr.status != "DRAFT":
        raise TransferConflictError("Only Draft stock transfers can be edited.")
    if actor.role == UserRole.WAREHOUSE_MANAGER.value and tr.created_by_id != actor.id:
        raise TransferForbiddenError("Warehouse Managers can only edit draft transfers they created.")

    src = payload.source_warehouse_id or tr.source_warehouse_id
    dst = payload.destination_warehouse_id or tr.destination_warehouse_id
    tdate = payload.transfer_date or tr.transfer_date
    edate = payload.expected_arrival_date if "expected_arrival_date" in payload.model_fields_set else tr.expected_arrival_date
    _validate_header_entities(db, company_id=tr.company_id, src_wh_id=src, dst_wh_id=dst, transfer_date=tdate, expected_arrival_date=edate, allowed_warehouse_ids=allowed_warehouse_ids)

    try:
        tr.source_warehouse_id = src
        tr.destination_warehouse_id = dst
        tr.transfer_date = tdate
        tr.expected_arrival_date = edate
        if "reason" in payload.model_fields_set:
            tr.reason = payload.reason.strip() if payload.reason else None
        if "notes" in payload.model_fields_set:
            tr.notes = payload.notes.strip() if payload.notes else None
        if payload.lines is not None:
            prepared = _prepare_lines(db, company_id=tr.company_id, line_inputs=payload.lines)
            for old in list(db.scalars(select(StockTransferLine).where(StockTransferLine.transfer_id == tr.id)).all()):
                db.delete(old)
            db.flush()
            for ln in prepared:
                db.add(StockTransferLine(company_id=tr.company_id, transfer_id=tr.id, **ln))
        tr.updated_at = _utc_now()
        _append_history(db, tr=tr, action="UPDATED", from_status="DRAFT", to_status="DRAFT", actor_id=actor.id, remarks="Updated draft transfer.")
        record_audit_event(
            db,
            action="stock_transfer.updated",
            entity_type="stock_transfer",
            entity_id=tr.id,
            entity_label=tr.transfer_number,
            actor=actor,
            company_id=tr.company_id,
            warehouse_id=tr.source_warehouse_id,
            changes={"after": {"status": tr.status}},
            metadata={
                "transfer_number": tr.transfer_number,
                "source_warehouse_id": str(tr.source_warehouse_id),
                "destination_warehouse_id": str(tr.destination_warehouse_id),
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise TransferConflictError("Could not update transfer due to a constraint conflict.") from exc
    return _build_detail(db.execute(_detail_query(tr.id)).unique().scalar_one())


def submit_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    remarks: str | None = None,
) -> StockTransferDetailOut:
    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    _check_view_scope(tr, allowed_warehouse_ids)
    if tr.status != "DRAFT":
        raise TransferConflictError(f"Cannot submit a transfer in '{tr.status}' status.")
    now = _utc_now()
    tr.status = "SUBMITTED"
    tr.submitted_by_id = actor.id
    tr.submitted_at = now
    tr.updated_at = now
    _append_history(db, tr=tr, action="SUBMITTED", from_status="DRAFT", to_status="SUBMITTED", actor_id=actor.id, remarks=remarks or "Submitted for approval.")
    record_audit_event(
        db,
        action="stock_transfer.submitted",
        entity_type="stock_transfer",
        entity_id=tr.id,
        entity_label=tr.transfer_number,
        actor=actor,
        company_id=tr.company_id,
        warehouse_id=tr.source_warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "SUBMITTED"}},
        metadata={"transfer_number": tr.transfer_number, "remarks": remarks},
        commit=False,
    )
    db.commit()
    return _build_detail(db.execute(_detail_query(tr.id)).unique().scalar_one())


def approve_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    payload: TransferApproveIn,
    actor: User,
    company_id: uuid.UUID | None,
) -> StockTransferDetailOut:
    if actor.role not in TRANSFER_ADMIN_ROLES:
        raise TransferForbiddenError("Only Super Admin or Company Admin can approve stock transfers.")

    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    if tr.status != "SUBMITTED":
        raise TransferConflictError(f"Only Submitted transfers can be approved (current: '{tr.status}').")

    lines = list(
        db.scalars(
            select(StockTransferLine).where(StockTransferLine.transfer_id == tr.id).order_by(StockTransferLine.line_number.asc())
        ).all()
    )
    overrides = {ln.transfer_line_id: Decimal(ln.approved_qty).quantize(Q4, rounding=ROUND_HALF_UP) for ln in (payload.lines or [])}
    for ln in lines:
        ln.approved_qty = overrides.get(ln.id, Decimal(ln.requested_qty).quantize(Q4, rounding=ROUND_HALF_UP))

    now = _utc_now()
    tr.status = "APPROVED"
    tr.approved_by_id = actor.id
    tr.approved_at = now
    tr.updated_at = now
    # Approval MUST NOT change inventory balances or insert ledger rows!
    _append_history(db, tr=tr, action="APPROVED", from_status="SUBMITTED", to_status="APPROVED", actor_id=actor.id, remarks=payload.remarks or "Approved transfer (stock moves on dispatch).")
    record_audit_event(
        db,
        action="stock_transfer.approved",
        entity_type="stock_transfer",
        entity_id=tr.id,
        entity_label=tr.transfer_number,
        actor=actor,
        company_id=tr.company_id,
        warehouse_id=tr.source_warehouse_id,
        changes={"before": {"status": "SUBMITTED"}, "after": {"status": "APPROVED"}},
        metadata={"transfer_number": tr.transfer_number},
        commit=False,
    )
    db.commit()
    return _build_detail(db.execute(_detail_query(tr.id)).unique().scalar_one())


def cancel_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    reason: str,
) -> StockTransferDetailOut:
    if actor.role not in TRANSFER_ADMIN_ROLES:
        raise TransferForbiddenError("Only Super Admin or Company Admin can cancel stock transfers.")

    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    if tr.status in ("FULLY_RECEIVED", "CANCELLED"):
        raise TransferConflictError(f"Cannot cancel a transfer in '{tr.status}' status.")

    # Block cancellation once any quantity has been dispatched!
    dispatched_total = db.scalar(
        select(func.coalesce(func.sum(StockTransferLine.dispatched_qty), 0)).where(StockTransferLine.transfer_id == tr.id)
    ) or ZERO4
    if Decimal(str(dispatched_total)) > ZERO4:
        raise TransferConflictError("Cannot cancel a transfer after goods have been dispatched. Resolve in-transit stock first.")

    prev = tr.status
    now = _utc_now()
    tr.status = "CANCELLED"
    tr.cancel_reason = reason.strip()
    tr.cancelled_by_id = actor.id
    tr.cancelled_at = now
    tr.updated_at = now
    _append_history(db, tr=tr, action="CANCELLED", from_status=prev, to_status="CANCELLED", actor_id=actor.id, remarks=reason.strip())
    record_audit_event(
        db,
        action="stock_transfer.cancelled",
        entity_type="stock_transfer",
        entity_id=tr.id,
        entity_label=tr.transfer_number,
        actor=actor,
        company_id=tr.company_id,
        warehouse_id=tr.source_warehouse_id,
        changes={"before": {"status": prev}, "after": {"status": "CANCELLED"}},
        metadata={"transfer_number": tr.transfer_number, "reason": reason.strip()},
        commit=False,
    )
    db.commit()
    return _build_detail(db.execute(_detail_query(tr.id)).unique().scalar_one())


def dispatch_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    payload: TransferDispatchIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    header_idempotency_key: str | None = None,
) -> StockTransferDispatchOut:
    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    # Source warehouse assignment REQUIRED for dispatch!
    if allowed_warehouse_ids is not None and tr.source_warehouse_id not in set(allowed_warehouse_ids):
        raise TransferForbiddenError("You must be assigned to the source warehouse to dispatch goods.")

    idem_key = _normalize_idempotency_key(header_idempotency_key or payload.idempotency_key)
    dispatch_date = _ensure_utc(payload.dispatch_date) if payload.dispatch_date else _utc_now()
    fingerprint = _compute_fingerprint(
        {
            "transfer_id": str(tr.id),
            "lines": sorted(
                [{"line_id": str(ln.transfer_line_id), "qty": _fmt4(Decimal(ln.dispatched_qty))} for ln in payload.lines],
                key=lambda x: x["line_id"],
            ),
            "override": payload.override_mismatch,
            "reason": (payload.override_reason or "").strip(),
        }
    )

    if idem_key is not None:
        existing = db.execute(
            select(StockTransferDispatch)
            .where(StockTransferDispatch.company_id == tr.company_id, StockTransferDispatch.idempotency_key == idem_key)
            .options(joinedload(StockTransferDispatch.dispatched_by), selectinload(StockTransferDispatch.lines).joinedload(StockTransferDispatchLine.product))
        ).unique().scalar_one_or_none()
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise TransferConflictError("Idempotency-Key was already used with a different dispatch payload.")
            return _build_dispatch_out(existing, transfer_number=tr.transfer_number, replayed=True)

    if tr.status not in ("APPROVED", "PARTIALLY_RECEIVED"):
        raise TransferConflictError(f"Only Approved transfers can be dispatched (current: '{tr.status}').")

    lines_stmt = (
        select(StockTransferLine)
        .where(StockTransferLine.transfer_id == tr.id)
        .order_by(StockTransferLine.product_id.asc(), StockTransferLine.id.asc())
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lines_stmt = lines_stmt.with_for_update()
    t_lines = list(db.scalars(lines_stmt).all())
    by_id = {ln.id: ln for ln in t_lines}

    seen: set[uuid.UUID] = set()
    exceeds_approved = False
    validated: list[tuple[StockTransferLine, Decimal]] = []
    dispatch_tracking: dict[uuid.UUID, TransferDispatchLineIn] = {}
    for req in payload.lines:
        if req.transfer_line_id in seen:
            raise TransferValidationError("Duplicate transfer_line_id in dispatch payload.")
        seen.add(req.transfer_line_id)
        ln = by_id.get(req.transfer_line_id)
        if ln is None:
            raise TransferNotFoundError("Transfer line not found on this transfer.")
        qty = Decimal(req.dispatched_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        try:
            _validate_discrete_quantity(qty, ln.uom)
        except Exception as exc:
            raise TransferValidationError(str(exc)) from exc
        if qty > _outstanding_dispatch(ln):
            exceeds_approved = True
        validated.append((ln, qty))
        dispatch_tracking[ln.id] = req

    override_used = False
    if exceeds_approved:
        if actor.role not in TRANSFER_ADMIN_ROLES:
            raise TransferForbiddenError("Dispatch quantity exceeds approved quantity. Admin override is required.")
        if not payload.override_mismatch or not (payload.override_reason and payload.override_reason.strip()):
            raise TransferValidationError("Admin override_mismatch and mandatory override_reason are required to dispatch above approved quantity.")
        override_used = True

    try:
        now = _utc_now()
        disp_num = _next_seq(db, tr.company_id, kind="TRD")
        dispatch = StockTransferDispatch(
            company_id=tr.company_id,
            transfer_id=tr.id,
            dispatch_number=disp_num,
            dispatch_date=dispatch_date,
            dispatched_by_id=actor.id,
            notes=payload.notes.strip() if payload.notes else None,
            override_used=override_used,
            override_reason=payload.override_reason.strip() if override_used and payload.override_reason else None,
            override_by_id=actor.id if override_used else None,
            override_at=now if override_used else None,
            idempotency_key=idem_key,
            request_fingerprint=fingerprint if idem_key else None,
            created_at=now,
        )
        db.add(dispatch)
        db.flush()

        # Lock SOURCE inventory balances in deterministic order.
        pids = sorted({v[0].product_id for v in validated}, key=str)
        locked = {pid: _lock_balance_row(db, company_id=tr.company_id, warehouse_id=tr.source_warehouse_id, product_id=pid) for pid in pids}

        for ln, qty in validated:
            bal = locked[ln.product_id]
            prev_oh = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_res = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            avail = (prev_oh - prev_res).quantize(Q4, rounding=ROUND_HALF_UP)
            if avail < qty:
                raise TransferConflictError(f"Line {ln.line_number}: insufficient available stock at source warehouse ({avail:.4f} < {qty:.4f}).")

            new_oh = (prev_oh - qty).quantize(Q4, rounding=ROUND_HALF_UP)
            bal.on_hand_qty = new_oh
            bal.updated_at = now

            ledger = StockLedgerEntry(
                company_id=tr.company_id,
                warehouse_id=tr.source_warehouse_id,
                product_id=ln.product_id,
                movement_type="TRANSFER_OUT",
                quantity_delta=-qty,
                previous_on_hand=prev_oh,
                new_on_hand=new_oh,
                previous_reserved=prev_res,
                new_reserved=prev_res,
                reference_type="stock_transfer_dispatch",
                reference_id=dispatch.id,
                idempotency_key=f"trd:{dispatch.id}:{ln.id}",
                reason_code="TRANSFER_OUT",
                remarks=f"Dispatched via {tr.transfer_number} ({disp_num})",
                transaction_date=dispatch_date,
                created_by_id=actor.id,
                created_at=now,
            )
            db.add(ledger)
            db.flush()
            from app.services.valuation_service import apply_outgoing_cost
            apply_outgoing_cost(
                db,
                company_id=tr.company_id,
                warehouse_id=tr.source_warehouse_id,
                product_id=ln.product_id,
                new_qty=new_oh,
                issued_qty=qty,
                movement_type="TRANSFER_OUT",
                stock_ledger_entry_id=ledger.id,
                source_reference=f"{tr.transfer_number} ({disp_num})",
                idempotency_key=f"val:tr_out:{dispatch.id}:{ln.id}",
                actor=actor,
            )

            req_tr = dispatch_tracking.get(ln.id)
            tr_batch_num = req_tr.batch_number.strip().upper() if req_tr and req_tr.batch_number and req_tr.batch_number.strip() else None
            tr_serials = req_tr.serial_numbers if req_tr else None
            tr_src_bin = req_tr.source_bin_id if req_tr else None
            tr_mfg = None
            tr_exp = None
            tr_serials_json = None
            prod_obj = db.get(Product, ln.product_id)
            from app.services.tracking_integration_service import (
                deduct_batches_fefo,
                deduct_from_bin,
                dispatch_serials_in_transit,
                dump_serials_json,
            )
            if tr_batch_num or (prod_obj is not None and (prod_obj.track_batches or prod_obj.track_expiry)):
                taken = deduct_batches_fefo(
                    db,
                    company_id=tr.company_id,
                    warehouse_id=tr.source_warehouse_id,
                    product_id=ln.product_id,
                    qty=qty,
                    explicit_batch_number=tr_batch_num,
                )
                if taken:
                    src_b = taken[0][0]
                    tr_batch_num = src_b.batch_number
                    tr_mfg = src_b.manufacturing_date
                    tr_exp = src_b.expiry_date
            if tr_serials:
                dispatch_serials_in_transit(
                    db,
                    company_id=tr.company_id,
                    warehouse_id=tr.source_warehouse_id,
                    product_id=ln.product_id,
                    serial_numbers=tr_serials,
                )
                tr_serials_json = dump_serials_json(tr_serials)
            if tr_src_bin is not None:
                deduct_from_bin(
                    db,
                    company_id=tr.company_id,
                    warehouse_id=tr.source_warehouse_id,
                    bin_id=tr_src_bin,
                    product_id=ln.product_id,
                    qty=qty,
                )

            db.add(StockTransferDispatchLine(
                company_id=tr.company_id,
                dispatch_id=dispatch.id,
                transfer_id=tr.id,
                transfer_line_id=ln.id,
                product_id=ln.product_id,
                dispatched_qty=qty,
                ledger_entry_id=ledger.id,
                batch_number=tr_batch_num,
                manufacturing_date=tr_mfg,
                expiry_date=tr_exp,
                serial_numbers_json=tr_serials_json,
                source_bin_id=tr_src_bin,
            ))
            ln.dispatched_qty = (Decimal(ln.dispatched_qty) + qty).quantize(Q4, rounding=ROUND_HALF_UP)

        tr.dispatched_by_id = actor.id
        tr.dispatched_at = now
        tr.updated_at = now
        _append_history(db, tr=tr, action="DISPATCHED", from_status=tr.status, to_status=tr.status, actor_id=actor.id, remarks=f"Dispatched {disp_num} from source warehouse.")
        record_audit_event(
            db,
            action="stock_transfer.dispatched",
            entity_type="stock_transfer",
            entity_id=dispatch.id,
            entity_label=disp_num,
            actor=actor,
            company_id=tr.company_id,
            warehouse_id=tr.source_warehouse_id,
            metadata={
                "transfer_id": str(tr.id),
                "transfer_number": tr.transfer_number,
                "dispatch_number": disp_num,
                "destination_warehouse_id": str(tr.destination_warehouse_id),
            },
            commit=False,
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            company_id=tr.company_id,
            warehouse_id=tr.destination_warehouse_id,
            event_type="TRANSFER_STATUS",
            severity="INFO",
            title=f"Transfer dispatched: {tr.transfer_number}",
            message=f"Dispatch {disp_num} is in transit to your warehouse.",
            entity_type="stock_transfer",
            entity_id=tr.id,
            dedupe_key=f"tr_disp:{dispatch.id}",
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise TransferConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        if idem_key is not None:
            existing = db.execute(
                select(StockTransferDispatch)
                .where(StockTransferDispatch.company_id == tr.company_id, StockTransferDispatch.idempotency_key == idem_key)
                .options(joinedload(StockTransferDispatch.dispatched_by), selectinload(StockTransferDispatch.lines).joinedload(StockTransferDispatchLine.product))
            ).unique().scalar_one_or_none()
            if existing is not None:
                return _build_dispatch_out(existing, transfer_number=tr.transfer_number, replayed=True)
        raise TransferConflictError("Could not dispatch transfer due to a concurrent conflict.") from exc

    loaded = db.execute(
        select(StockTransferDispatch)
        .where(StockTransferDispatch.id == dispatch.id)
        .options(joinedload(StockTransferDispatch.dispatched_by), selectinload(StockTransferDispatch.lines).joinedload(StockTransferDispatchLine.product))
    ).unique().scalar_one()
    return _build_dispatch_out(loaded, transfer_number=tr.transfer_number)


def receive_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    payload: TransferReceiptIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    header_idempotency_key: str | None = None,
) -> StockTransferReceiptOut:
    tr = _lock_transfer(db, transfer_id=transfer_id, company_id=company_id)
    # Destination warehouse assignment REQUIRED for receipt!
    if allowed_warehouse_ids is not None and tr.destination_warehouse_id not in set(allowed_warehouse_ids):
        raise TransferForbiddenError("You must be assigned to the destination warehouse to receive goods.")

    idem_key = _normalize_idempotency_key(header_idempotency_key or payload.idempotency_key)
    receipt_date = _ensure_utc(payload.receipt_date) if payload.receipt_date else _utc_now()
    fingerprint = _compute_fingerprint(
        {
            "transfer_id": str(tr.id),
            "lines": sorted(
                [
                    {"line_id": str(ln.transfer_line_id), "acc": _fmt4(Decimal(ln.accepted_qty)), "rej": _fmt4(Decimal(ln.rejected_qty)), "reason": (ln.rejection_reason or "").strip()}
                    for ln in payload.lines
                ],
                key=lambda x: x["line_id"],
            ),
        }
    )

    if idem_key is not None:
        existing = db.execute(
            select(StockTransferReceipt)
            .where(StockTransferReceipt.company_id == tr.company_id, StockTransferReceipt.idempotency_key == idem_key)
            .options(joinedload(StockTransferReceipt.destination_warehouse), joinedload(StockTransferReceipt.received_by), selectinload(StockTransferReceipt.lines).joinedload(StockTransferReceiptLine.product))
        ).unique().scalar_one_or_none()
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise TransferConflictError("Idempotency-Key was already used with a different receipt payload.")
            return _build_receipt_out(existing, transfer_number=tr.transfer_number, replayed=True)

    if tr.status not in ("APPROVED", "PARTIALLY_RECEIVED"):
        raise TransferConflictError(f"Transfer in '{tr.status}' status cannot receive goods.")

    lines_stmt = (
        select(StockTransferLine)
        .where(StockTransferLine.transfer_id == tr.id)
        .order_by(StockTransferLine.product_id.asc(), StockTransferLine.id.asc())
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lines_stmt = lines_stmt.with_for_update()
    t_lines = list(db.scalars(lines_stmt).all())
    by_id = {ln.id: ln for ln in t_lines}

    seen: set[uuid.UUID] = set()
    validated: list[tuple[StockTransferLine, Decimal, Decimal, str | None, str | None]] = []
    receipt_tracking: dict[uuid.UUID, TransferReceiptLineIn] = {}
    for req in payload.lines:
        if req.transfer_line_id in seen:
            raise TransferValidationError("Duplicate transfer_line_id in receipt payload.")
        seen.add(req.transfer_line_id)
        ln = by_id.get(req.transfer_line_id)
        if ln is None:
            raise TransferNotFoundError("Transfer line not found on this transfer.")
        acc = Decimal(req.accepted_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        rej = Decimal(req.rejected_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        if acc + rej <= ZERO4:
            raise TransferValidationError(f"Line {ln.line_number}: accepted + rejected quantity must be greater than zero.")
        if rej > ZERO4 and not (req.rejection_reason and req.rejection_reason.strip()):
            raise TransferValidationError(f"Line {ln.line_number}: rejection_reason is required when rejected quantity > 0.")
        try:
            if acc > ZERO4:
                _validate_discrete_quantity(acc, ln.uom)
            if rej > ZERO4:
                _validate_discrete_quantity(rej, ln.uom)
        except Exception as exc:
            raise TransferValidationError(str(exc)) from exc
        in_transit = _in_transit(ln)
        if acc + rej > in_transit:
            raise TransferConflictError(f"Line {ln.line_number}: receipt quantity ({(acc + rej):.4f}) exceeds in-transit quantity ({in_transit:.4f}).")
        validated.append((ln, acc, rej, req.rejection_reason.strip() if req.rejection_reason else None, req.remarks.strip() if req.remarks else None))
        receipt_tracking[ln.id] = req

    try:
        now = _utc_now()
        rec_num = _next_seq(db, tr.company_id, kind="TRR")
        receipt = StockTransferReceipt(
            company_id=tr.company_id,
            transfer_id=tr.id,
            destination_warehouse_id=tr.destination_warehouse_id,
            receipt_number=rec_num,
            receipt_date=receipt_date,
            received_by_id=actor.id,
            notes=payload.notes.strip() if payload.notes else None,
            idempotency_key=idem_key,
            request_fingerprint=fingerprint if idem_key else None,
            posted_at=now,
            created_at=now,
        )
        db.add(receipt)
        db.flush()

        # Lock DESTINATION inventory balances deterministically.
        pids = sorted({v[0].product_id for v in validated}, key=str)
        locked = {pid: _lock_balance_row(db, company_id=tr.company_id, warehouse_id=tr.destination_warehouse_id, product_id=pid) for pid in pids}

        for ln, acc, rej, rej_reason, remarks in validated:
            ledger_id: uuid.UUID | None = None
            if acc > ZERO4:
                bal = locked[ln.product_id]
                prev_oh = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
                prev_res = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
                new_oh = (prev_oh + acc).quantize(Q4, rounding=ROUND_HALF_UP)
                bal.on_hand_qty = new_oh
                bal.updated_at = now

                ledger = StockLedgerEntry(
                    company_id=tr.company_id,
                    warehouse_id=tr.destination_warehouse_id,
                    product_id=ln.product_id,
                    movement_type="TRANSFER_IN",
                    quantity_delta=acc,
                    previous_on_hand=prev_oh,
                    new_on_hand=new_oh,
                    previous_reserved=prev_res,
                    new_reserved=prev_res,
                    reference_type="stock_transfer_receipt",
                    reference_id=receipt.id,
                    idempotency_key=f"trr:{receipt.id}:{ln.id}",
                    reason_code="TRANSFER_IN",
                    remarks=remarks or f"Received via {tr.transfer_number} ({rec_num})",
                    transaction_date=receipt_date,
                    created_by_id=actor.id,
                    created_at=now,
                )
                db.add(ledger)
                db.flush()
                ledger_id = ledger.id
                from app.services.valuation_service import (
                    apply_incoming_cost,
                    get_transfer_dispatch_unit_cost,
                )
                dispatch_cost = get_transfer_dispatch_unit_cost(
                    db,
                    company_id=tr.company_id,
                    source_warehouse_id=tr.source_warehouse_id,
                    product_id=ln.product_id,
                    transfer_number=tr.transfer_number,
                )
                if dispatch_cost is not None:
                    apply_incoming_cost(
                        db,
                        company_id=tr.company_id,
                        warehouse_id=tr.destination_warehouse_id,
                        product_id=ln.product_id,
                        existing_qty=prev_oh,
                        received_qty=acc,
                        unit_cost=dispatch_cost,
                        movement_type="TRANSFER_IN",
                        stock_ledger_entry_id=ledger.id,
                        source_reference=f"{tr.transfer_number} ({rec_num})",
                        idempotency_key=f"val:tr_in:{receipt.id}:{ln.id}",
                        actor=actor,
                    )

            req_tr = receipt_tracking.get(ln.id)
            tr_batch_num = req_tr.batch_number.strip().upper() if req_tr and req_tr.batch_number and req_tr.batch_number.strip() else None
            tr_mfg = req_tr.manufacturing_date if req_tr else None
            tr_exp = req_tr.expiry_date if req_tr else None
            tr_serials = req_tr.serial_numbers if req_tr else None
            tr_dst_bin = req_tr.destination_bin_id if req_tr else None
            tr_serials_json = None
            if acc > ZERO4:
                from app.services.tracking_integration_service import (
                    allocate_to_bin,
                    dump_serials_json,
                    parse_serials_json,
                    receive_into_batch,
                    receive_serials_from_transit,
                )
                # Recover persisted batch/expiry/serial identity from latest dispatch line if omitted
                last_disp = db.execute(
                    select(StockTransferDispatchLine)
                    .where(
                        StockTransferDispatchLine.company_id == tr.company_id,
                        StockTransferDispatchLine.transfer_line_id == ln.id,
                    )
                    .order_by(StockTransferDispatchLine.id.desc())
                    .limit(1)
                ).scalar_one_or_none()
                if last_disp is not None:
                    if not tr_batch_num and last_disp.batch_number:
                        tr_batch_num = last_disp.batch_number
                        tr_mfg = tr_mfg or last_disp.manufacturing_date
                        tr_exp = tr_exp or last_disp.expiry_date
                    if not tr_serials and last_disp.serial_numbers_json:
                        tr_serials = parse_serials_json(last_disp.serial_numbers_json)
                dst_batch = receive_into_batch(
                    db,
                    company_id=tr.company_id,
                    warehouse_id=tr.destination_warehouse_id,
                    product_id=ln.product_id,
                    qty=acc,
                    batch_number=tr_batch_num,
                    manufacturing_date=tr_mfg,
                    expiry_date=tr_exp,
                )
                if tr_serials:
                    receive_serials_from_transit(
                        db,
                        company_id=tr.company_id,
                        destination_warehouse_id=tr.destination_warehouse_id,
                        product_id=ln.product_id,
                        serial_numbers=tr_serials,
                        batch_id=dst_batch.id if dst_batch is not None else None,
                    )
                    tr_serials_json = dump_serials_json(tr_serials)
                if tr_dst_bin is not None:
                    allocate_to_bin(
                        db,
                        company_id=tr.company_id,
                        warehouse_id=tr.destination_warehouse_id,
                        bin_id=tr_dst_bin,
                        product_id=ln.product_id,
                        qty=acc,
                    )

            db.add(StockTransferReceiptLine(
                company_id=tr.company_id,
                receipt_id=receipt.id,
                transfer_id=tr.id,
                transfer_line_id=ln.id,
                product_id=ln.product_id,
                accepted_qty=acc,
                rejected_qty=rej,
                rejection_reason=rej_reason,
                remarks=remarks,
                ledger_entry_id=ledger_id,
                batch_number=tr_batch_num,
                serial_numbers_json=tr_serials_json,
                destination_bin_id=tr_dst_bin,
            ))
            ln.received_accepted_qty = (Decimal(ln.received_accepted_qty) + acc).quantize(Q4, rounding=ROUND_HALF_UP)
            ln.received_rejected_qty = (Decimal(ln.received_rejected_qty) + rej).quantize(Q4, rounding=ROUND_HALF_UP)

        prev_status = tr.status
        all_done = all(
            (Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)) >= Decimal(ln.approved_qty)
            and _in_transit(ln) == ZERO4
            for ln in t_lines
        )
        tr.status = "FULLY_RECEIVED" if all_done else "PARTIALLY_RECEIVED"
        tr.received_by_id = actor.id
        tr.received_at = now
        tr.updated_at = now
        _append_history(db, tr=tr, action="RECEIPT_POSTED", from_status=prev_status, to_status=tr.status, actor_id=actor.id, remarks=f"Posted receipt {rec_num}.")
        record_audit_event(
            db,
            action="stock_transfer.received",
            entity_type="stock_transfer",
            entity_id=receipt.id,
            entity_label=rec_num,
            actor=actor,
            company_id=tr.company_id,
            warehouse_id=tr.destination_warehouse_id,
            changes={"before": {"status": prev_status}, "after": {"status": tr.status}},
            metadata={
                "transfer_id": str(tr.id),
                "transfer_number": tr.transfer_number,
                "receipt_number": rec_num,
                "source_warehouse_id": str(tr.source_warehouse_id),
            },
            commit=False,
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            company_id=tr.company_id,
            warehouse_id=tr.source_warehouse_id,
            event_type="TRANSFER_STATUS",
            severity="INFO",
            title=f"Transfer received: {tr.transfer_number}",
            message=f"Receipt {rec_num} posted (status: {tr.status}).",
            entity_type="stock_transfer",
            entity_id=tr.id,
            dedupe_key=f"tr_rec:{receipt.id}",
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise TransferConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        if idem_key is not None:
            existing = db.execute(
                select(StockTransferReceipt)
                .where(StockTransferReceipt.company_id == tr.company_id, StockTransferReceipt.idempotency_key == idem_key)
                .options(joinedload(StockTransferReceipt.destination_warehouse), joinedload(StockTransferReceipt.received_by), selectinload(StockTransferReceipt.lines).joinedload(StockTransferReceiptLine.product))
            ).unique().scalar_one_or_none()
            if existing is not None:
                return _build_receipt_out(existing, transfer_number=tr.transfer_number, replayed=True)
        raise TransferConflictError("Could not post receipt due to a concurrent conflict.") from exc

    loaded = db.execute(
        select(StockTransferReceipt)
        .where(StockTransferReceipt.id == receipt.id)
        .options(joinedload(StockTransferReceipt.destination_warehouse), joinedload(StockTransferReceipt.received_by), selectinload(StockTransferReceipt.lines).joinedload(StockTransferReceiptLine.product))
    ).unique().scalar_one()
    return _build_receipt_out(loaded, transfer_number=tr.transfer_number)


def list_transfers(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    search: str | None = None,
    status_filter: str | None = None,
    source_warehouse_id: uuid.UUID | None = None,
    destination_warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedTransferResponse[StockTransferListItemOut]:
    stmt = select(StockTransfer)
    if company_id is not None:
        stmt = stmt.where(StockTransfer.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedTransferResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(
            or_(
                StockTransfer.source_warehouse_id.in_(allowed_warehouse_ids),
                StockTransfer.destination_warehouse_id.in_(allowed_warehouse_ids),
            )
        )
    if source_warehouse_id is not None:
        stmt = stmt.where(StockTransfer.source_warehouse_id == source_warehouse_id)
    if destination_warehouse_id is not None:
        stmt = stmt.where(StockTransfer.destination_warehouse_id == destination_warehouse_id)
    if status_filter:
        stmt = stmt.where(StockTransfer.status == status_filter)
    if date_from is not None:
        stmt = stmt.where(StockTransfer.transfer_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(StockTransfer.transfer_date <= date_to)
    if product_id is not None:
        stmt = stmt.where(StockTransfer.id.in_(select(StockTransferLine.transfer_id).where(StockTransferLine.product_id == product_id)))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(StockTransfer.transfer_number.ilike(pat), StockTransfer.reason.ilike(pat)))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(StockTransfer.source_warehouse),
                joinedload(StockTransfer.destination_warehouse),
                joinedload(StockTransfer.created_by),
                joinedload(StockTransfer.approved_by),
                selectinload(StockTransfer.lines),
            )
            .order_by(StockTransfer.created_at.desc(), StockTransfer.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedTransferResponse(items=[_build_list_item(r) for r in rows], total=total, page=page, page_size=page_size)


def get_transfer_detail(
    db: Session, *, transfer_id: uuid.UUID, company_id: uuid.UUID | None, allowed_warehouse_ids: list[uuid.UUID] | None
) -> StockTransferDetailOut:
    tr = db.execute(_detail_query(transfer_id)).unique().scalar_one_or_none()
    if tr is None:
        raise TransferNotFoundError("Stock transfer not found.")
    if company_id is not None and tr.company_id != company_id:
        raise TransferNotFoundError("Stock transfer not found.")
    _check_view_scope(tr, allowed_warehouse_ids)
    return _build_detail(tr)


def list_transfer_receipts(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    transfer_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedTransferResponse[StockTransferReceiptOut]:
    stmt = select(StockTransferReceipt).join(StockTransfer, StockTransfer.id == StockTransferReceipt.transfer_id)
    if company_id is not None:
        stmt = stmt.where(StockTransferReceipt.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedTransferResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(
            or_(
                StockTransfer.source_warehouse_id.in_(allowed_warehouse_ids),
                StockTransfer.destination_warehouse_id.in_(allowed_warehouse_ids),
            )
        )
    if transfer_id is not None:
        stmt = stmt.where(StockTransferReceipt.transfer_id == transfer_id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(StockTransferReceipt.transfer),
                joinedload(StockTransferReceipt.destination_warehouse),
                joinedload(StockTransferReceipt.received_by),
                selectinload(StockTransferReceipt.lines).joinedload(StockTransferReceiptLine.product),
            )
            .order_by(StockTransferReceipt.receipt_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedTransferResponse(
        items=[_build_receipt_out(r, transfer_number=r.transfer.transfer_number) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def list_in_transit_items(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> list[InTransitItemOut]:
    stmt = (
        select(StockTransferLine)
        .join(StockTransfer, StockTransfer.id == StockTransferLine.transfer_id)
        .where(
            StockTransfer.status.in_(("APPROVED", "PARTIALLY_RECEIVED")),
            StockTransferLine.dispatched_qty > (StockTransferLine.received_accepted_qty + StockTransferLine.received_rejected_qty),
        )
        .options(
            joinedload(StockTransferLine.product),
            joinedload(StockTransferLine.transfer).joinedload(StockTransfer.source_warehouse),
            joinedload(StockTransferLine.transfer).joinedload(StockTransfer.destination_warehouse),
        )
    )
    if company_id is not None:
        stmt = stmt.where(StockTransfer.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return []
        stmt = stmt.where(
            or_(
                StockTransfer.source_warehouse_id.in_(allowed_warehouse_ids),
                StockTransfer.destination_warehouse_id.in_(allowed_warehouse_ids),
            )
        )
    rows = list(db.execute(stmt).unique().scalars().all())
    return [
        InTransitItemOut(
            transfer_id=ln.transfer.id,
            transfer_number=ln.transfer.transfer_number,
            transfer_line_id=ln.id,
            source_warehouse=_wh_ref(ln.transfer.source_warehouse),
            destination_warehouse=_wh_ref(ln.transfer.destination_warehouse),
            product=_prod_ref(ln.product),
            dispatched_qty=_fmt4(ln.dispatched_qty),
            received_accepted_qty=_fmt4(ln.received_accepted_qty),
            received_rejected_qty=_fmt4(ln.received_rejected_qty),
            in_transit_qty=_fmt4(_in_transit(ln)),
            dispatched_at=_ensure_utc(ln.transfer.dispatched_at) if ln.transfer.dispatched_at else None,
            expected_arrival_date=ln.transfer.expected_arrival_date,
        )
        for ln in rows
    ]
