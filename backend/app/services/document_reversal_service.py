"""Safe, atomic full reversal service for posted Goods Receipts and Goods Issues (G-08).

Guarantees:
- Original GoodsReceipt, GoodsIssue, and StockLedgerEntry rows are NEVER edited or deleted.
- Full reversal creates compensating immutable StockLedgerEntry rows (PURCHASE_RETURN / SALES_RETURN)
  referencing the original ledger entry via `reversed_entry_id`.
- Unique constraint on (company_id, document_type, original_document_id) + row locks prevent
  duplicate or concurrent reversals.
- GRN reversal reverses ONLY `accepted_qty` (never `rejected_qty`) and enforces negative/reserved
  stock constraints.
- GI reversal restores `on_hand_qty` and restores `reserved_qty` ONLY when parent SO is not CANCELLED.
- G-05 audit event is emitted in the exact same database transaction (`commit=False`).
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
import secrets
from typing import Any
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import (
    DocumentReversal,
    GoodsIssue,
    GoodsIssueLine,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderHistory,
    PurchaseOrderLine,
    SalesOrder,
    SalesOrderHistory,
    SalesOrderLine,
    StockLedgerEntry,
    User,
    UserRole,
)
from app.schemas.document_reversals import (
    DocumentReversalOut,
    DocumentReversalRefUser,
    DocumentReversalRefWarehouse,
    PaginatedDocumentReversalsOut,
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

REVERSAL_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _gen_reversal_number(prefix: str, now: datetime) -> str:
    return f"{prefix}-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _to_out(rev: DocumentReversal) -> DocumentReversalOut:
    return DocumentReversalOut(
        id=rev.id,
        company_id=rev.company_id,
        warehouse=DocumentReversalRefWarehouse(
            id=rev.warehouse.id,
            code=rev.warehouse.code,
            name=rev.warehouse.name,
        ),
        document_type=rev.document_type,
        original_document_id=rev.original_document_id,
        original_document_number=rev.original_document_number,
        reversal_number=rev.reversal_number,
        parent_order_id=rev.parent_order_id,
        parent_order_number=rev.parent_order_number,
        reason=rev.reason,
        notes=rev.notes,
        status=rev.status,
        reversed_by=DocumentReversalRefUser(
            id=rev.reversed_by.id,
            email=rev.reversed_by.email,
            full_name=rev.reversed_by.full_name,
            role=rev.reversed_by.role,
        ),
        reversed_at=rev.reversed_at,
        line_summary_json=list(rev.line_summary_json or []),
        created_at=rev.created_at,
    )


def _detail_stmt(reversal_id: uuid.UUID):
    return (
        select(DocumentReversal)
        .options(
            joinedload(DocumentReversal.warehouse),
            joinedload(DocumentReversal.reversed_by),
        )
        .where(DocumentReversal.id == reversal_id)
    )


def list_document_reversals(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    document_type: str | None = None,
    original_document_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedDocumentReversalsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    filters = []
    if company_id is not None:
        filters.append(DocumentReversal.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedDocumentReversalsOut(
                items=[], total=0, page=page, page_size=page_size, total_pages=0
            )
        filters.append(DocumentReversal.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id, allowed_warehouse_ids)
        filters.append(DocumentReversal.warehouse_id == warehouse_id)
    if document_type and document_type.strip() and document_type.upper() != "ALL":
        filters.append(DocumentReversal.document_type == document_type.strip().upper())
    if original_document_id is not None:
        filters.append(DocumentReversal.original_document_id == original_document_id)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(
            or_(
                DocumentReversal.reversal_number.ilike(pat),
                DocumentReversal.original_document_number.ilike(pat),
                DocumentReversal.parent_order_number.ilike(pat),
                DocumentReversal.reason.ilike(pat),
            )
        )

    base = select(DocumentReversal)
    if filters:
        base = base.where(*filters)

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows = list(
        db.scalars(
            base.options(
                joinedload(DocumentReversal.warehouse),
                joinedload(DocumentReversal.reversed_by),
            )
            .order_by(DocumentReversal.reversed_at.desc(), DocumentReversal.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedDocumentReversalsOut(
        items=[_to_out(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_document_reversal(
    db: Session,
    *,
    reversal_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> DocumentReversalOut:
    stmt = _detail_stmt(reversal_id)
    if company_id is not None:
        stmt = stmt.where(DocumentReversal.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Reversal record not found.")
        stmt = stmt.where(DocumentReversal.warehouse_id.in_(allowed_warehouse_ids))
    rev = db.execute(stmt).unique().scalar_one_or_none()
    if rev is None:
        raise InventoryNotFoundError("Reversal record not found.")
    return _to_out(rev)


def reverse_goods_receipt(
    db: Session,
    *,
    receipt_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
    notes: str | None = None,
) -> DocumentReversalOut:
    if actor.role not in REVERSAL_ROLES:
        raise InventoryForbiddenError("You do not have permission to reverse goods receipts.")

    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 3:
        raise InventoryValidationError("Reversal reason must be at least 3 characters.")

    stmt = select(GoodsReceipt).where(GoodsReceipt.id == receipt_id)
    if company_id is not None:
        stmt = stmt.where(GoodsReceipt.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Goods receipt not found.")
        stmt = stmt.where(GoodsReceipt.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()

    receipt = db.execute(stmt).scalar_one_or_none()
    if receipt is None:
        raise InventoryNotFoundError("Goods receipt not found.")
    if receipt.status != "POSTED":
        raise InventoryConflictError(f"Only POSTED goods receipts can be reversed (current: '{receipt.status}').")

    existing_rev = db.execute(
        select(DocumentReversal.id).where(
            DocumentReversal.company_id == receipt.company_id,
            DocumentReversal.document_type == "GOODS_RECEIPT",
            DocumentReversal.original_document_id == receipt.id,
        )
    ).scalar_one_or_none()
    if existing_rev is not None:
        raise InventoryConflictError(f"Goods receipt {receipt.receipt_number} has already been reversed.")

    po_stmt = select(PurchaseOrder).where(PurchaseOrder.id == receipt.purchase_order_id)
    if _is_postgres(db):
        po_stmt = po_stmt.with_for_update()
    po = db.execute(po_stmt).scalar_one()

    po_lines_stmt = (
        select(PurchaseOrderLine)
        .where(PurchaseOrderLine.purchase_order_id == po.id)
        .order_by(PurchaseOrderLine.product_id.asc(), PurchaseOrderLine.id.asc())
    )
    if _is_postgres(db):
        po_lines_stmt = po_lines_stmt.with_for_update()
    po_lines = list(db.scalars(po_lines_stmt).all())
    po_lines_by_id = {ln.id: ln for ln in po_lines}

    gr_lines = list(
        db.scalars(
            select(GoodsReceiptLine)
            .where(GoodsReceiptLine.goods_receipt_id == receipt.id)
            .order_by(GoodsReceiptLine.product_id.asc(), GoodsReceiptLine.id.asc())
        ).all()
    )
    if not gr_lines:
        raise InventoryConflictError("Goods receipt has no lines to reverse.")

    # Lock balances deterministically
    unique_pids = sorted({ln.product_id for ln in gr_lines}, key=str)
    locked_balances: dict[uuid.UUID, InventoryBalance] = {
        pid: _lock_balance_row(
            db,
            company_id=receipt.company_id,
            warehouse_id=receipt.warehouse_id,
            product_id=pid,
        )
        for pid in unique_pids
    }

    now = _utc_now()
    rev_number = _gen_reversal_number("GRNR", now)
    line_summary: list[dict[str, Any]] = []

    try:
        reversal = DocumentReversal(
            company_id=receipt.company_id,
            warehouse_id=receipt.warehouse_id,
            document_type="GOODS_RECEIPT",
            original_document_id=receipt.id,
            original_document_number=receipt.receipt_number,
            reversal_number=rev_number,
            parent_order_id=po.id,
            parent_order_number=po.po_number,
            reason=cleaned_reason,
            notes=notes.strip() if notes and notes.strip() else None,
            status="REVERSED",
            reversed_by_id=actor.id,
            reversed_at=now,
            line_summary_json=[],
            created_at=now,
        )
        db.add(reversal)
        db.flush()

        for gr_ln in gr_lines:
            accepted = Decimal(gr_ln.accepted_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            rejected = Decimal(gr_ln.rejected_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            bal = locked_balances[gr_ln.product_id]
            prev_on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_reserved = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            ledger_id_str: str | None = None

            if accepted > ZERO:
                new_on_hand = (prev_on_hand - accepted).quantize(Q4, rounding=ROUND_HALF_UP)
                if new_on_hand < ZERO:
                    raise InventoryConflictError(
                        f"Cannot reverse GRN {receipt.receipt_number}: current on-hand ({_fmt(prev_on_hand)}) "
                        f"is less than accepted qty ({_fmt(accepted)})."
                    )
                if new_on_hand < prev_reserved:
                    raise InventoryConflictError(
                        f"Cannot reverse GRN {receipt.receipt_number}: reversal would drop on-hand ({_fmt(new_on_hand)}) "
                        f"below reserved quantity ({_fmt(prev_reserved)})."
                    )
                bal.on_hand_qty = new_on_hand
                if po.status != "CANCELLED":
                    bal.incoming_qty = (Decimal(bal.incoming_qty) + accepted).quantize(Q4, rounding=ROUND_HALF_UP)
                bal.updated_at = now
                db.add(bal)

                ledger_entry = StockLedgerEntry(
                    company_id=receipt.company_id,
                    warehouse_id=receipt.warehouse_id,
                    product_id=gr_ln.product_id,
                    movement_type="PURCHASE_RETURN",
                    quantity_delta=-accepted,
                    previous_on_hand=prev_on_hand,
                    new_on_hand=new_on_hand,
                    previous_reserved=prev_reserved,
                    new_reserved=prev_reserved,
                    reference_type="GOODS_RECEIPT_REVERSAL",
                    reference_id=reversal.id,
                    idempotency_key=f"grnr:{receipt.id}:{gr_ln.id}",
                    reason_code="REVERSAL",
                    remarks=f"Reversal {rev_number} of GRN {receipt.receipt_number}: {cleaned_reason}",
                    transaction_date=now,
                    created_by_id=actor.id,
                    created_at=now,
                    reversed_entry_id=gr_ln.ledger_entry_id,
                )
                db.add(ledger_entry)
                db.flush()
                ledger_id_str = str(ledger_entry.id)
                from app.services.valuation_service import apply_reversal_cost
                apply_reversal_cost(
                    db,
                    company_id=receipt.company_id,
                    warehouse_id=receipt.warehouse_id,
                    product_id=gr_ln.product_id,
                    original_ledger_entry_id=gr_ln.ledger_entry_id,
                    reversal_qty_delta=-accepted,
                    new_qty=new_on_hand,
                    stock_ledger_entry_id=ledger_entry.id,
                    source_reference=f"{rev_number} ({receipt.receipt_number})",
                    idempotency_key=f"val:grnr:{receipt.id}:{gr_ln.id}",
                    actor=actor,
                )

            po_ln = po_lines_by_id.get(gr_ln.purchase_order_line_id)
            if po_ln is not None and po.status != "CANCELLED":
                po_ln.received_accepted_qty = max(
                    ZERO, Decimal(po_ln.received_accepted_qty) - accepted
                ).quantize(Q4, rounding=ROUND_HALF_UP)
                po_ln.received_rejected_qty = max(
                    ZERO, Decimal(po_ln.received_rejected_qty) - rejected
                ).quantize(Q4, rounding=ROUND_HALF_UP)

            line_summary.append(
                {
                    "product_id": str(gr_ln.product_id),
                    "reversed_accepted_qty": _fmt(accepted),
                    "ignored_rejected_qty": _fmt(rejected),
                    "original_ledger_entry_id": str(gr_ln.ledger_entry_id) if gr_ln.ledger_entry_id else None,
                    "compensating_ledger_entry_id": ledger_id_str,
                }
            )

        reversal.line_summary_json = line_summary

        prev_po_status = po.status
        if po.status != "CANCELLED":
            total_received_any = any(
                (Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)) > ZERO
                for ln in po_lines
            )
            all_complete = all(
                (Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)) >= Decimal(ln.ordered_qty)
                for ln in po_lines
            )
            po.status = "FULLY_RECEIVED" if all_complete else ("PARTIALLY_RECEIVED" if total_received_any else "APPROVED")
            po.updated_at = now
            db.add(
                PurchaseOrderHistory(
                    company_id=po.company_id,
                    purchase_order_id=po.id,
                    action="UPDATED",
                    from_status=prev_po_status,
                    to_status=po.status,
                    actor_id=actor.id,
                    remarks=f"Reversed GRN {receipt.receipt_number} via {rev_number}: {cleaned_reason}",
                    created_at=now,
                )
            )

        record_audit_event(
            db,
            action="goods_receipt.reversed",
            entity_type="document_reversal",
            entity_id=reversal.id,
            entity_label=rev_number,
            actor=actor,
            company_id=receipt.company_id,
            warehouse_id=receipt.warehouse_id,
            changes={"before": {"po_status": prev_po_status}, "after": {"po_status": po.status}},
            metadata={
                "original_document_id": str(receipt.id),
                "original_document_number": receipt.receipt_number,
                "reversal_number": rev_number,
                "po_number": po.po_number,
                "reason": cleaned_reason,
                "line_count": len(line_summary),
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InventoryConflictError(
            f"Goods receipt {receipt.receipt_number} was already reversed concurrently."
        ) from exc

    loaded = db.execute(_detail_stmt(reversal.id)).unique().scalar_one()
    return _to_out(loaded)


def reverse_goods_issue(
    db: Session,
    *,
    issue_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    reason: str,
    notes: str | None = None,
) -> DocumentReversalOut:
    if actor.role not in REVERSAL_ROLES:
        raise InventoryForbiddenError("You do not have permission to reverse goods issues.")

    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 3:
        raise InventoryValidationError("Reversal reason must be at least 3 characters.")

    stmt = select(GoodsIssue).where(GoodsIssue.id == issue_id)
    if company_id is not None:
        stmt = stmt.where(GoodsIssue.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            raise InventoryNotFoundError("Goods issue not found.")
        stmt = stmt.where(GoodsIssue.warehouse_id.in_(allowed_warehouse_ids))
    if _is_postgres(db):
        stmt = stmt.with_for_update()

    gi = db.execute(stmt).scalar_one_or_none()
    if gi is None:
        raise InventoryNotFoundError("Goods issue not found.")
    if gi.status != "POSTED":
        raise InventoryConflictError(f"Only POSTED goods issues can be reversed (current: '{gi.status}').")

    existing_rev = db.execute(
        select(DocumentReversal.id).where(
            DocumentReversal.company_id == gi.company_id,
            DocumentReversal.document_type == "GOODS_ISSUE",
            DocumentReversal.original_document_id == gi.id,
        )
    ).scalar_one_or_none()
    if existing_rev is not None:
        raise InventoryConflictError(f"Goods issue {gi.issue_number} has already been reversed.")

    so_stmt = select(SalesOrder).where(SalesOrder.id == gi.sales_order_id)
    if _is_postgres(db):
        so_stmt = so_stmt.with_for_update()
    so = db.execute(so_stmt).scalar_one()

    so_lines_stmt = (
        select(SalesOrderLine)
        .where(SalesOrderLine.sales_order_id == so.id)
        .order_by(SalesOrderLine.product_id.asc(), SalesOrderLine.id.asc())
    )
    if _is_postgres(db):
        so_lines_stmt = so_lines_stmt.with_for_update()
    so_lines = list(db.scalars(so_lines_stmt).all())
    so_lines_by_id = {ln.id: ln for ln in so_lines}

    gi_lines = list(
        db.scalars(
            select(GoodsIssueLine)
            .where(GoodsIssueLine.goods_issue_id == gi.id)
            .order_by(GoodsIssueLine.product_id.asc(), GoodsIssueLine.id.asc())
        ).all()
    )
    if not gi_lines:
        raise InventoryConflictError("Goods issue has no lines to reverse.")

    unique_pids = sorted({ln.product_id for ln in gi_lines}, key=str)
    locked_balances: dict[uuid.UUID, InventoryBalance] = {
        pid: _lock_balance_row(
            db,
            company_id=gi.company_id,
            warehouse_id=gi.warehouse_id,
            product_id=pid,
        )
        for pid in unique_pids
    }

    now = _utc_now()
    rev_number = _gen_reversal_number("GIR", now)
    line_summary: list[dict[str, Any]] = []
    restore_reservation = so.status != "CANCELLED"

    try:
        reversal = DocumentReversal(
            company_id=gi.company_id,
            warehouse_id=gi.warehouse_id,
            document_type="GOODS_ISSUE",
            original_document_id=gi.id,
            original_document_number=gi.issue_number,
            reversal_number=rev_number,
            parent_order_id=so.id,
            parent_order_number=so.so_number,
            reason=cleaned_reason,
            notes=notes.strip() if notes and notes.strip() else None,
            status="REVERSED",
            reversed_by_id=actor.id,
            reversed_at=now,
            line_summary_json=[],
            created_at=now,
        )
        db.add(reversal)
        db.flush()

        for gi_ln in gi_lines:
            issued = Decimal(gi_ln.issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            bal = locked_balances[gi_ln.product_id]
            prev_on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_reserved = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            new_on_hand = (prev_on_hand + issued).quantize(Q4, rounding=ROUND_HALF_UP)
            new_reserved = (
                (prev_reserved + issued).quantize(Q4, rounding=ROUND_HALF_UP)
                if restore_reservation
                else prev_reserved
            )

            bal.on_hand_qty = new_on_hand
            bal.reserved_qty = new_reserved
            bal.updated_at = now
            db.add(bal)

            ledger_entry = StockLedgerEntry(
                company_id=gi.company_id,
                warehouse_id=gi.warehouse_id,
                product_id=gi_ln.product_id,
                movement_type="SALES_RETURN",
                quantity_delta=issued,
                previous_on_hand=prev_on_hand,
                new_on_hand=new_on_hand,
                previous_reserved=prev_reserved,
                new_reserved=new_reserved,
                reference_type="GOODS_ISSUE_REVERSAL",
                reference_id=reversal.id,
                idempotency_key=f"gir:{gi.id}:{gi_ln.id}",
                reason_code="REVERSAL",
                remarks=f"Reversal {rev_number} of GI {gi.issue_number}: {cleaned_reason}",
                transaction_date=now,
                created_by_id=actor.id,
                created_at=now,
                reversed_entry_id=gi_ln.ledger_entry_id,
            )
            db.add(ledger_entry)
            db.flush()
            from app.services.valuation_service import apply_reversal_cost
            apply_reversal_cost(
                db,
                company_id=gi.company_id,
                warehouse_id=gi.warehouse_id,
                product_id=gi_ln.product_id,
                original_ledger_entry_id=gi_ln.ledger_entry_id,
                reversal_qty_delta=issued,
                new_qty=new_on_hand,
                stock_ledger_entry_id=ledger_entry.id,
                source_reference=f"{rev_number} ({gi.issue_number})",
                idempotency_key=f"val:gir:{gi.id}:{gi_ln.id}",
                actor=actor,
            )

            so_ln = so_lines_by_id.get(gi_ln.sales_order_line_id)
            if so_ln is not None and restore_reservation:
                so_ln.fulfilled_qty = max(ZERO, Decimal(so_ln.fulfilled_qty) - issued).quantize(Q4, rounding=ROUND_HALF_UP)
                so_ln.reserved_qty = (Decimal(so_ln.reserved_qty) + issued).quantize(Q4, rounding=ROUND_HALF_UP)

            line_summary.append(
                {
                    "product_id": str(gi_ln.product_id),
                    "reversed_issued_qty": _fmt(issued),
                    "reservation_restored": restore_reservation,
                    "original_ledger_entry_id": str(gi_ln.ledger_entry_id) if gi_ln.ledger_entry_id else None,
                    "compensating_ledger_entry_id": str(ledger_entry.id),
                }
            )

        reversal.line_summary_json = line_summary

        prev_so_status = so.status
        if restore_reservation:
            any_fulfilled = any(Decimal(ln.fulfilled_qty) > ZERO for ln in so_lines)
            all_done = all(Decimal(ln.fulfilled_qty) >= Decimal(ln.ordered_qty) for ln in so_lines)
            so.status = "FULLY_FULFILLED" if all_done else ("PARTIALLY_FULFILLED" if any_fulfilled else "APPROVED")
            so.updated_at = now
            db.add(
                SalesOrderHistory(
                    company_id=so.company_id,
                    sales_order_id=so.id,
                    action="UPDATED",
                    from_status=prev_so_status,
                    to_status=so.status,
                    actor_id=actor.id,
                    remarks=f"Reversed GI {gi.issue_number} via {rev_number}: {cleaned_reason}",
                    created_at=now,
                )
            )

        record_audit_event(
            db,
            action="goods_issue.reversed",
            entity_type="document_reversal",
            entity_id=reversal.id,
            entity_label=rev_number,
            actor=actor,
            company_id=gi.company_id,
            warehouse_id=gi.warehouse_id,
            changes={"before": {"so_status": prev_so_status}, "after": {"so_status": so.status}},
            metadata={
                "original_document_id": str(gi.id),
                "original_document_number": gi.issue_number,
                "reversal_number": rev_number,
                "so_number": so.so_number,
                "reason": cleaned_reason,
                "reservation_restored": restore_reservation,
                "line_count": len(line_summary),
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InventoryConflictError(
            f"Goods issue {gi.issue_number} was already reversed concurrently."
        ) from exc

    loaded = db.execute(_detail_stmt(reversal.id)).unique().scalar_one()
    return _to_out(loaded)
