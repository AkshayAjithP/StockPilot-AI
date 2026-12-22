"""Purchase Returns and Sales Returns service (G-09).

Supports partial and full returns against posted Goods Receipts and Goods Issues:
- Purchase Return: returns previously accepted GRN quantities back to supplier.
  Enforces cumulative cap against `gr_line.accepted_qty` (never returns rejected qty).
  Enforces non-negative and reserved-stock policies.
- Sales Return: receives previously issued GI quantities back from customer.
  Enforces cumulative cap against `gi_line.issued_qty`.
  Only `accepted_qty` increases `on_hand_qty` (`rejected_qty` / damaged disposition
  is recorded without inflating sellable stock). Never recreates invalid reservations.
- All ledger entries are immutable `PURCHASE_RETURN` / `SALES_RETURN` rows with unique
  idempotency keys. G-05 audit events are written inside the same transaction.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
import secrets
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    GoodsIssue,
    GoodsIssueLine,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReturn,
    PurchaseReturnLine,
    SalesOrder,
    SalesOrderLine,
    SalesReturn,
    SalesReturnLine,
    StockLedgerEntry,
    User,
    UserRole,
)
from app.schemas.returns import (
    PaginatedReturnsOut,
    PurchaseReturnCreateIn,
    ReturnLineOut,
    ReturnOut,
    SalesReturnCreateIn,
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
    _lock_balance_row,
    _validate_warehouse_scope,
)

RETURN_WRITE_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _gen_num(prefix: str, now: datetime) -> str:
    return f"{prefix}-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _pr_detail_stmt(ret_id: uuid.UUID):
    return (
        select(PurchaseReturn)
        .options(
            joinedload(PurchaseReturn.warehouse),
            joinedload(PurchaseReturn.supplier),
            joinedload(PurchaseReturn.goods_receipt),
            joinedload(PurchaseReturn.purchase_order),
            joinedload(PurchaseReturn.created_by),
            selectinload(PurchaseReturn.lines).joinedload(PurchaseReturnLine.product),
        )
        .where(PurchaseReturn.id == ret_id)
    )


def _sr_detail_stmt(ret_id: uuid.UUID):
    return (
        select(SalesReturn)
        .options(
            joinedload(SalesReturn.warehouse),
            joinedload(SalesReturn.customer),
            joinedload(SalesReturn.goods_issue),
            joinedload(SalesReturn.sales_order),
            joinedload(SalesReturn.created_by),
            selectinload(SalesReturn.lines).joinedload(SalesReturnLine.product),
        )
        .where(SalesReturn.id == ret_id)
    )


def _pr_to_out(pr: PurchaseReturn) -> ReturnOut:
    return ReturnOut(
        id=pr.id,
        company_id=pr.company_id,
        return_type="PURCHASE_RETURN",
        return_number=pr.return_number,
        status=pr.status,
        warehouse_id=pr.warehouse_id,
        warehouse_code=pr.warehouse.code,
        warehouse_name=pr.warehouse.name,
        party_name=pr.supplier.name,
        order_number=pr.purchase_order.po_number,
        source_document_id=pr.goods_receipt_id,
        source_document_number=pr.goods_receipt.receipt_number,
        reason=pr.reason,
        notes=pr.notes,
        created_by_name=pr.created_by.full_name,
        posted_at=pr.posted_at,
        cancelled_at=pr.cancelled_at,
        cancel_reason=pr.cancel_reason,
        created_at=pr.created_at,
        lines=[
            ReturnLineOut(
                id=ln.id,
                source_line_id=ln.goods_receipt_line_id,
                product_id=ln.product_id,
                product_sku=ln.product.sku,
                product_name=ln.product.name,
                quantity=_fmt(ln.quantity),
                unit_price_snapshot=str(ln.unit_price_snapshot) if ln.unit_price_snapshot is not None else None,
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in pr.lines
        ],
    )


def _sr_to_out(sr: SalesReturn) -> ReturnOut:
    return ReturnOut(
        id=sr.id,
        company_id=sr.company_id,
        return_type="SALES_RETURN",
        return_number=sr.return_number,
        status=sr.status,
        warehouse_id=sr.warehouse_id,
        warehouse_code=sr.warehouse.code,
        warehouse_name=sr.warehouse.name,
        party_name=sr.customer.name,
        order_number=sr.sales_order.so_number,
        source_document_id=sr.goods_issue_id,
        source_document_number=sr.goods_issue.issue_number,
        reason=sr.reason,
        notes=sr.notes,
        created_by_name=sr.created_by.full_name,
        posted_at=sr.posted_at,
        cancelled_at=sr.cancelled_at,
        cancel_reason=sr.cancel_reason,
        created_at=sr.created_at,
        lines=[
            ReturnLineOut(
                id=ln.id,
                source_line_id=ln.goods_issue_line_id,
                product_id=ln.product_id,
                product_sku=ln.product.sku,
                product_name=ln.product.name,
                accepted_qty=_fmt(ln.accepted_qty),
                rejected_qty=_fmt(ln.rejected_qty),
                unit_price_snapshot=str(ln.unit_price_snapshot) if ln.unit_price_snapshot is not None else None,
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in sr.lines
        ],
    )


# ─── Purchase Returns ────────────────────────────────────────────────────────

def _posted_pr_qty_for_grn_line(db: Session, grn_line_id: uuid.UUID) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(PurchaseReturnLine.quantity), 0))
        .join(PurchaseReturn, PurchaseReturn.id == PurchaseReturnLine.purchase_return_id)
        .where(
            PurchaseReturnLine.goods_receipt_line_id == grn_line_id,
            PurchaseReturn.status == "POSTED",
        )
    )
    return Decimal(str(total or 0)).quantize(Q4, rounding=ROUND_HALF_UP)


def list_purchase_returns(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    status_filter: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedReturnsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    base = select(PurchaseReturn)
    if company_id is not None:
        base = base.where(PurchaseReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedReturnsOut(items=[], total=0, page=page, page_size=page_size, total_pages=0)
        base = base.where(PurchaseReturn.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
        base = base.where(PurchaseReturn.warehouse_id == warehouse_id)
    if status_filter and status_filter.strip() and status_filter.upper() != "ALL":
        base = base.where(PurchaseReturn.status == status_filter.strip().upper())

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = list(
        db.scalars(
            base.options(
                joinedload(PurchaseReturn.warehouse),
                joinedload(PurchaseReturn.supplier),
                joinedload(PurchaseReturn.goods_receipt),
                joinedload(PurchaseReturn.purchase_order),
                joinedload(PurchaseReturn.created_by),
                selectinload(PurchaseReturn.lines).joinedload(PurchaseReturnLine.product),
            )
            .order_by(PurchaseReturn.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedReturnsOut(
        items=[_pr_to_out(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )


def create_purchase_return(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    payload: PurchaseReturnCreateIn,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to create purchase returns.")

    gr_stmt = select(GoodsReceipt).where(GoodsReceipt.id == payload.goods_receipt_id)
    if company_id is not None:
        gr_stmt = gr_stmt.where(GoodsReceipt.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Goods receipt not found.")
        gr_stmt = gr_stmt.where(GoodsReceipt.warehouse_id.in_(allowed_warehouse_ids))
    gr = db.execute(gr_stmt).scalar_one_or_none()
    if gr is None:
        raise InventoryNotFoundError("Goods receipt not found.")
    if gr.status != "POSTED":
        raise InventoryConflictError("Returns can only be created against POSTED goods receipts.")

    po = db.get(PurchaseOrder, gr.purchase_order_id)
    assert po is not None
    gr_lines = {ln.id: ln for ln in db.scalars(select(GoodsReceiptLine).where(GoodsReceiptLine.goods_receipt_id == gr.id)).all()}
    po_lines = {ln.id: ln for ln in db.scalars(select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id)).all()}

    seen: set[uuid.UUID] = set()
    prepared = []
    for req_ln in payload.lines:
        if req_ln.goods_receipt_line_id in seen:
            raise InventoryValidationError("Duplicate goods_receipt_line_id in return payload.")
        seen.add(req_ln.goods_receipt_line_id)
        gr_ln = gr_lines.get(req_ln.goods_receipt_line_id)
        if gr_ln is None:
            raise InventoryNotFoundError("Goods receipt line does not belong to this GRN.")
        qty = Decimal(req_ln.quantity).quantize(Q4, rounding=ROUND_HALF_UP)
        already = _posted_pr_qty_for_grn_line(db, gr_ln.id)
        remaining = (Decimal(gr_ln.accepted_qty) - already).quantize(Q4, rounding=ROUND_HALF_UP)
        if qty > remaining:
            raise InventoryConflictError(
                f"Return quantity ({_fmt(qty)}) exceeds remaining returnable accepted quantity ({_fmt(remaining)})."
            )
        po_ln = po_lines.get(gr_ln.purchase_order_line_id)
        prepared.append((gr_ln, qty, po_ln.unit_price if po_ln else None, req_ln))

    now = _utc_now()
    ret_num = _gen_num("PR", now)
    pr = PurchaseReturn(
        company_id=gr.company_id,
        warehouse_id=gr.warehouse_id,
        supplier_id=po.supplier_id,
        purchase_order_id=po.id,
        goods_receipt_id=gr.id,
        return_number=ret_num,
        status="DRAFT",
        reason=payload.reason,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        created_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(pr)
    db.flush()
    from app.services.tracking_integration_service import dump_serials_json
    for gr_ln, qty, unit_price, req_ln in prepared:
        db.add(
            PurchaseReturnLine(
                purchase_return_id=pr.id,
                company_id=gr.company_id,
                goods_receipt_line_id=gr_ln.id,
                product_id=gr_ln.product_id,
                quantity=qty,
                unit_price_snapshot=unit_price,
                batch_number=(req_ln.batch_number.strip().upper() if req_ln.batch_number and req_ln.batch_number.strip() else gr_ln.batch_number),
                serial_numbers_json=dump_serials_json(req_ln.serial_numbers),
                bin_id=req_ln.bin_id or gr_ln.bin_id,
            )
        )
    record_audit_event(
        db,
        action="purchase_return.created",
        entity_type="purchase_return",
        entity_id=pr.id,
        entity_label=ret_num,
        actor=actor,
        company_id=gr.company_id,
        warehouse_id=gr.warehouse_id,
        metadata={"grn_number": gr.receipt_number, "reason": payload.reason, "line_count": len(prepared)},
        commit=False,
    )
    db.commit()
    return _pr_to_out(db.execute(_pr_detail_stmt(pr.id)).unique().scalar_one())


def post_purchase_return(
    db: Session,
    *,
    return_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to post purchase returns.")

    stmt = select(PurchaseReturn).where(PurchaseReturn.id == return_id)
    if company_id is not None:
        stmt = stmt.where(PurchaseReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Purchase return not found.")
        stmt = stmt.where(PurchaseReturn.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    pr = db.execute(stmt).scalar_one_or_none()
    if pr is None:
        raise InventoryNotFoundError("Purchase return not found.")
    if pr.status == "POSTED":
        return _pr_to_out(db.execute(_pr_detail_stmt(pr.id)).unique().scalar_one())
    if pr.status != "DRAFT":
        raise InventoryConflictError(f"Only DRAFT purchase returns can be posted (current: '{pr.status}').")

    lines = list(
        db.scalars(
            select(PurchaseReturnLine)
            .where(PurchaseReturnLine.purchase_return_id == pr.id)
            .order_by(PurchaseReturnLine.product_id.asc(), PurchaseReturnLine.id.asc())
        ).all()
    )
    gr = db.get(GoodsReceipt, pr.goods_receipt_id)
    assert gr is not None
    unique_pids = sorted({ln.product_id for ln in lines}, key=str)
    locked_balances = {
        pid: _lock_balance_row(db, company_id=pr.company_id, warehouse_id=pr.warehouse_id, product_id=pid)
        for pid in unique_pids
    }
    now = _utc_now()
    try:
        for ln in lines:
            gr_ln = db.get(GoodsReceiptLine, ln.goods_receipt_line_id)
            assert gr_ln is not None
            already = _posted_pr_qty_for_grn_line(db, gr_ln.id)
            remaining = (Decimal(gr_ln.accepted_qty) - already).quantize(Q4, rounding=ROUND_HALF_UP)
            qty = Decimal(ln.quantity).quantize(Q4, rounding=ROUND_HALF_UP)
            if qty > remaining:
                raise InventoryConflictError(
                    f"Return quantity ({_fmt(qty)}) exceeds remaining returnable accepted quantity ({_fmt(remaining)})."
                )
            bal = locked_balances[ln.product_id]
            prev_on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_reserved = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            new_on_hand = (prev_on_hand - qty).quantize(Q4, rounding=ROUND_HALF_UP)
            if new_on_hand < ZERO:
                raise InventoryConflictError(f"Insufficient on-hand stock ({_fmt(prev_on_hand)}) to return {_fmt(qty)}.")
            if new_on_hand < prev_reserved:
                raise InventoryConflictError(
                    f"Cannot return {_fmt(qty)}: on-hand ({_fmt(new_on_hand)}) would drop below reserved ({_fmt(prev_reserved)})."
                )
            bal.on_hand_qty = new_on_hand
            bal.updated_at = now
            ledger = StockLedgerEntry(
                company_id=pr.company_id,
                warehouse_id=pr.warehouse_id,
                product_id=ln.product_id,
                movement_type="PURCHASE_RETURN",
                quantity_delta=-qty,
                previous_on_hand=prev_on_hand,
                new_on_hand=new_on_hand,
                previous_reserved=prev_reserved,
                new_reserved=prev_reserved,
                reference_type="PURCHASE_RETURN",
                reference_id=pr.id,
                idempotency_key=f"pr:{pr.id}:{ln.id}",
                reason_code="REVERSAL",
                remarks=f"Purchase Return {pr.return_number} against {gr.receipt_number}: {pr.reason}",
                transaction_date=now,
                created_by_id=actor.id,
                created_at=now,
            )
            db.add(ledger)
            db.flush()
            ln.ledger_entry_id = ledger.id
            from app.services.valuation_service import apply_outgoing_cost
            apply_outgoing_cost(
                db,
                company_id=pr.company_id,
                warehouse_id=pr.warehouse_id,
                product_id=ln.product_id,
                new_qty=new_on_hand,
                issued_qty=qty,
                movement_type="PURCHASE_RETURN",
                stock_ledger_entry_id=ledger.id,
                source_reference=f"{pr.return_number} ({gr.receipt_number})",
                idempotency_key=f"val:pr:{pr.id}:{ln.id}",
                actor=actor,
            )
            from app.services.tracking_integration_service import (
                deduct_batches_fefo,
                deduct_from_bin,
                parse_serials_json,
                return_serials_to_supplier,
            )
            if ln.batch_number:
                deduct_batches_fefo(
                    db,
                    company_id=pr.company_id,
                    warehouse_id=pr.warehouse_id,
                    product_id=ln.product_id,
                    qty=qty,
                    explicit_batch_number=ln.batch_number,
                )
            pr_serials = parse_serials_json(ln.serial_numbers_json)
            if pr_serials:
                return_serials_to_supplier(
                    db,
                    company_id=pr.company_id,
                    warehouse_id=pr.warehouse_id,
                    product_id=ln.product_id,
                    serial_numbers=pr_serials,
                )
            if ln.bin_id is not None:
                deduct_from_bin(
                    db,
                    company_id=pr.company_id,
                    warehouse_id=pr.warehouse_id,
                    bin_id=ln.bin_id,
                    product_id=ln.product_id,
                    qty=qty,
                )

        pr.status = "POSTED"
        pr.posted_by_id = actor.id
        pr.posted_at = now
        pr.updated_at = now
        record_audit_event(
            db,
            action="purchase_return.posted",
            entity_type="purchase_return",
            entity_id=pr.id,
            entity_label=pr.return_number,
            actor=actor,
            company_id=pr.company_id,
            warehouse_id=pr.warehouse_id,
            changes={"before": {"status": "DRAFT"}, "after": {"status": "POSTED"}},
            metadata={"grn_number": gr.receipt_number, "reason": pr.reason},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise InventoryConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise InventoryConflictError("Concurrent purchase return posting conflict. Please retry.") from exc

    return _pr_to_out(db.execute(_pr_detail_stmt(pr.id)).unique().scalar_one())


def cancel_purchase_return(
    db: Session,
    *,
    return_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to cancel purchase returns.")
    stmt = select(PurchaseReturn).where(PurchaseReturn.id == return_id)
    if company_id is not None:
        stmt = stmt.where(PurchaseReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Purchase return not found.")
        stmt = stmt.where(PurchaseReturn.warehouse_id.in_(allowed_warehouse_ids))
    pr = db.execute(stmt).scalar_one_or_none()
    if pr is None:
        raise InventoryNotFoundError("Purchase return not found.")
    if pr.status != "DRAFT":
        raise InventoryConflictError(f"Only DRAFT purchase returns can be cancelled (current: '{pr.status}').")

    now = _utc_now()
    pr.status = "CANCELLED"
    pr.cancelled_at = now
    pr.cancel_reason = reason.strip()
    pr.updated_at = now
    record_audit_event(
        db,
        action="purchase_return.cancelled",
        entity_type="purchase_return",
        entity_id=pr.id,
        entity_label=pr.return_number,
        actor=actor,
        company_id=pr.company_id,
        warehouse_id=pr.warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "CANCELLED"}},
        metadata={"reason": pr.cancel_reason},
        commit=False,
    )
    db.commit()
    return _pr_to_out(db.execute(_pr_detail_stmt(pr.id)).unique().scalar_one())


# ─── Sales Returns ───────────────────────────────────────────────────────────

def _posted_sr_total_for_gi_line(db: Session, gi_line_id: uuid.UUID) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(SalesReturnLine.accepted_qty + SalesReturnLine.rejected_qty), 0))
        .join(SalesReturn, SalesReturn.id == SalesReturnLine.sales_return_id)
        .where(
            SalesReturnLine.goods_issue_line_id == gi_line_id,
            SalesReturn.status == "POSTED",
        )
    )
    return Decimal(str(total or 0)).quantize(Q4, rounding=ROUND_HALF_UP)


def list_sales_returns(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    status_filter: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedReturnsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    base = select(SalesReturn)
    if company_id is not None:
        base = base.where(SalesReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedReturnsOut(items=[], total=0, page=page, page_size=page_size, total_pages=0)
        base = base.where(SalesReturn.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
        base = base.where(SalesReturn.warehouse_id == warehouse_id)
    if status_filter and status_filter.strip() and status_filter.upper() != "ALL":
        base = base.where(SalesReturn.status == status_filter.strip().upper())

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = list(
        db.scalars(
            base.options(
                joinedload(SalesReturn.warehouse),
                joinedload(SalesReturn.customer),
                joinedload(SalesReturn.goods_issue),
                joinedload(SalesReturn.sales_order),
                joinedload(SalesReturn.created_by),
                selectinload(SalesReturn.lines).joinedload(SalesReturnLine.product),
            )
            .order_by(SalesReturn.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedReturnsOut(
        items=[_sr_to_out(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )


def create_sales_return(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    payload: SalesReturnCreateIn,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to create sales returns.")

    gi_stmt = select(GoodsIssue).where(GoodsIssue.id == payload.goods_issue_id)
    if company_id is not None:
        gi_stmt = gi_stmt.where(GoodsIssue.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Goods issue not found.")
        gi_stmt = gi_stmt.where(GoodsIssue.warehouse_id.in_(allowed_warehouse_ids))
    gi = db.execute(gi_stmt).scalar_one_or_none()
    if gi is None:
        raise InventoryNotFoundError("Goods issue not found.")
    if gi.status != "POSTED":
        raise InventoryConflictError("Returns can only be created against POSTED goods issues.")

    so = db.get(SalesOrder, gi.sales_order_id)
    assert so is not None
    gi_lines = {ln.id: ln for ln in db.scalars(select(GoodsIssueLine).where(GoodsIssueLine.goods_issue_id == gi.id)).all()}
    so_lines = {ln.id: ln for ln in db.scalars(select(SalesOrderLine).where(SalesOrderLine.sales_order_id == so.id)).all()}

    seen: set[uuid.UUID] = set()
    prepared = []
    for req_ln in payload.lines:
        if req_ln.goods_issue_line_id in seen:
            raise InventoryValidationError("Duplicate goods_issue_line_id in return payload.")
        seen.add(req_ln.goods_issue_line_id)
        gi_ln = gi_lines.get(req_ln.goods_issue_line_id)
        if gi_ln is None:
            raise InventoryNotFoundError("Goods issue line does not belong to this GI.")
        acc = Decimal(req_ln.accepted_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        rej = Decimal(req_ln.rejected_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        total_req = (acc + rej).quantize(Q4, rounding=ROUND_HALF_UP)
        if total_req <= ZERO:
            raise InventoryValidationError("At least one of accepted_qty or rejected_qty must be greater than zero.")
        already = _posted_sr_total_for_gi_line(db, gi_ln.id)
        remaining = (Decimal(gi_ln.issued_qty) - already).quantize(Q4, rounding=ROUND_HALF_UP)
        if total_req > remaining:
            raise InventoryConflictError(
                f"Return quantity ({_fmt(total_req)}) exceeds remaining returnable issued quantity ({_fmt(remaining)})."
            )
        so_ln = so_lines.get(gi_ln.sales_order_line_id)
        prepared.append((gi_ln, acc, rej, so_ln.unit_price if so_ln else None, req_ln))

    now = _utc_now()
    ret_num = _gen_num("SR", now)
    sr = SalesReturn(
        company_id=gi.company_id,
        warehouse_id=gi.warehouse_id,
        customer_id=so.customer_id,
        sales_order_id=so.id,
        goods_issue_id=gi.id,
        return_number=ret_num,
        status="DRAFT",
        reason=payload.reason,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        created_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(sr)
    db.flush()
    from app.services.tracking_integration_service import dump_serials_json
    for gi_ln, acc, rej, unit_price, req_ln in prepared:
        db.add(
            SalesReturnLine(
                sales_return_id=sr.id,
                company_id=gi.company_id,
                goods_issue_line_id=gi_ln.id,
                product_id=gi_ln.product_id,
                accepted_qty=acc,
                rejected_qty=rej,
                unit_price_snapshot=unit_price,
                batch_number=(req_ln.batch_number.strip().upper() if req_ln.batch_number and req_ln.batch_number.strip() else gi_ln.batch_number),
                serial_numbers_json=dump_serials_json(req_ln.serial_numbers),
                damaged_serial_numbers_json=dump_serials_json(req_ln.damaged_serial_numbers),
                bin_id=req_ln.bin_id or gi_ln.bin_id,
            )
        )
    record_audit_event(
        db,
        action="sales_return.created",
        entity_type="sales_return",
        entity_id=sr.id,
        entity_label=ret_num,
        actor=actor,
        company_id=gi.company_id,
        warehouse_id=gi.warehouse_id,
        metadata={"gi_number": gi.issue_number, "reason": payload.reason, "line_count": len(prepared)},
        commit=False,
    )
    db.commit()
    return _sr_to_out(db.execute(_sr_detail_stmt(sr.id)).unique().scalar_one())


def post_sales_return(
    db: Session,
    *,
    return_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to post sales returns.")

    stmt = select(SalesReturn).where(SalesReturn.id == return_id)
    if company_id is not None:
        stmt = stmt.where(SalesReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Sales return not found.")
        stmt = stmt.where(SalesReturn.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    sr = db.execute(stmt).scalar_one_or_none()
    if sr is None:
        raise InventoryNotFoundError("Sales return not found.")
    if sr.status == "POSTED":
        return _sr_to_out(db.execute(_sr_detail_stmt(sr.id)).unique().scalar_one())
    if sr.status != "DRAFT":
        raise InventoryConflictError(f"Only DRAFT sales returns can be posted (current: '{sr.status}').")

    lines = list(
        db.scalars(
            select(SalesReturnLine)
            .where(SalesReturnLine.sales_return_id == sr.id)
            .order_by(SalesReturnLine.product_id.asc(), SalesReturnLine.id.asc())
        ).all()
    )
    gi = db.get(GoodsIssue, sr.goods_issue_id)
    assert gi is not None
    unique_pids = sorted({ln.product_id for ln in lines}, key=str)
    locked_balances = {
        pid: _lock_balance_row(db, company_id=sr.company_id, warehouse_id=sr.warehouse_id, product_id=pid)
        for pid in unique_pids
    }
    now = _utc_now()
    try:
        for ln in lines:
            gi_ln = db.get(GoodsIssueLine, ln.goods_issue_line_id)
            assert gi_ln is not None
            already = _posted_sr_total_for_gi_line(db, gi_ln.id)
            remaining = (Decimal(gi_ln.issued_qty) - already).quantize(Q4, rounding=ROUND_HALF_UP)
            acc = Decimal(ln.accepted_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            rej = Decimal(ln.rejected_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            if (acc + rej) > remaining:
                raise InventoryConflictError(
                    f"Return quantity ({_fmt(acc + rej)}) exceeds remaining returnable issued quantity ({_fmt(remaining)})."
                )
            # ONLY accepted_qty enters on_hand_qty (rejected/damaged does NOT inflate sellable stock).
            if acc > ZERO:
                bal = locked_balances[ln.product_id]
                prev_on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
                prev_reserved = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
                new_on_hand = (prev_on_hand + acc).quantize(Q4, rounding=ROUND_HALF_UP)
                bal.on_hand_qty = new_on_hand
                bal.updated_at = now
                ledger = StockLedgerEntry(
                    company_id=sr.company_id,
                    warehouse_id=sr.warehouse_id,
                    product_id=ln.product_id,
                    movement_type="SALES_RETURN",
                    quantity_delta=acc,
                    previous_on_hand=prev_on_hand,
                    new_on_hand=new_on_hand,
                    previous_reserved=prev_reserved,
                    new_reserved=prev_reserved,
                    reference_type="SALES_RETURN",
                    reference_id=sr.id,
                    idempotency_key=f"sr:{sr.id}:{ln.id}",
                    reason_code="REVERSAL",
                    remarks=f"Sales Return {sr.return_number} against {gi.issue_number}: {sr.reason}",
                    transaction_date=now,
                    created_by_id=actor.id,
                    created_at=now,
                )
                db.add(ledger)
                db.flush()
                ln.ledger_entry_id = ledger.id
                from app.services.valuation_service import (
                    apply_incoming_cost,
                    get_valuation_unit_cost_for_ledger_entry,
                )
                gi_ln_orig = db.get(GoodsIssueLine, ln.goods_issue_line_id) if ln.goods_issue_line_id else None
                orig_unit_cost = get_valuation_unit_cost_for_ledger_entry(
                    db,
                    company_id=sr.company_id,
                    stock_ledger_entry_id=gi_ln_orig.ledger_entry_id if gi_ln_orig else None,
                )
                if orig_unit_cost is not None:
                    apply_incoming_cost(
                        db,
                        company_id=sr.company_id,
                        warehouse_id=sr.warehouse_id,
                        product_id=ln.product_id,
                        existing_qty=prev_on_hand,
                        received_qty=acc,
                        unit_cost=orig_unit_cost,
                        movement_type="SALES_RETURN",
                        stock_ledger_entry_id=ledger.id,
                        source_reference=f"{sr.return_number} ({gi.issue_number})",
                        idempotency_key=f"val:sr:{sr.id}:{ln.id}",
                        actor=actor,
                    )
                from app.services.tracking_integration_service import (
                    allocate_to_bin,
                    parse_serials_json,
                    receive_into_batch,
                    restore_serial_on_return,
                )
                if ln.batch_number:
                    receive_into_batch(
                        db,
                        company_id=sr.company_id,
                        warehouse_id=sr.warehouse_id,
                        product_id=ln.product_id,
                        qty=acc,
                        batch_number=ln.batch_number,
                    )
                for sn in parse_serials_json(ln.serial_numbers_json):
                    restore_serial_on_return(
                        db,
                        company_id=sr.company_id,
                        warehouse_id=sr.warehouse_id,
                        product_id=ln.product_id,
                        serial_number=sn,
                        damaged=False,
                    )
                if ln.bin_id is not None:
                    allocate_to_bin(
                        db,
                        company_id=sr.company_id,
                        warehouse_id=sr.warehouse_id,
                        bin_id=ln.bin_id,
                        product_id=ln.product_id,
                        qty=acc,
                    )
            # Always mark explicitly damaged returned serials as DAMAGED (never AVAILABLE)
            from app.services.tracking_integration_service import (
                parse_serials_json as _parse_sn_dmg,
                restore_serial_on_return as _restore_sn_dmg,
            )
            for sn_dmg in _parse_sn_dmg(ln.damaged_serial_numbers_json):
                _restore_sn_dmg(
                    db,
                    company_id=sr.company_id,
                    warehouse_id=sr.warehouse_id,
                    product_id=ln.product_id,
                    serial_number=sn_dmg,
                    damaged=True,
                )

        sr.status = "POSTED"
        sr.posted_by_id = actor.id
        sr.posted_at = now
        sr.updated_at = now
        record_audit_event(
            db,
            action="sales_return.posted",
            entity_type="sales_return",
            entity_id=sr.id,
            entity_label=sr.return_number,
            actor=actor,
            company_id=sr.company_id,
            warehouse_id=sr.warehouse_id,
            changes={"before": {"status": "DRAFT"}, "after": {"status": "POSTED"}},
            metadata={"gi_number": gi.issue_number, "reason": sr.reason},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise InventoryConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise InventoryConflictError("Concurrent sales return posting conflict. Please retry.") from exc

    return _sr_to_out(db.execute(_sr_detail_stmt(sr.id)).unique().scalar_one())


def cancel_sales_return(
    db: Session,
    *,
    return_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
) -> ReturnOut:
    if actor.role not in RETURN_WRITE_ROLES:
        raise InventoryForbiddenError("You do not have permission to cancel sales returns.")
    stmt = select(SalesReturn).where(SalesReturn.id == return_id)
    if company_id is not None:
        stmt = stmt.where(SalesReturn.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Sales return not found.")
        stmt = stmt.where(SalesReturn.warehouse_id.in_(allowed_warehouse_ids))
    sr = db.execute(stmt).scalar_one_or_none()
    if sr is None:
        raise InventoryNotFoundError("Sales return not found.")
    if sr.status != "DRAFT":
        raise InventoryConflictError(f"Only DRAFT sales returns can be cancelled (current: '{sr.status}').")

    now = _utc_now()
    sr.status = "CANCELLED"
    sr.cancelled_at = now
    sr.cancel_reason = reason.strip()
    sr.updated_at = now
    record_audit_event(
        db,
        action="sales_return.cancelled",
        entity_type="sales_return",
        entity_id=sr.id,
        entity_label=sr.return_number,
        actor=actor,
        company_id=sr.company_id,
        warehouse_id=sr.warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "CANCELLED"}},
        metadata={"reason": sr.cancel_reason},
        commit=False,
    )
    db.commit()
    return _sr_to_out(db.execute(_sr_detail_stmt(sr.id)).unique().scalar_one())
