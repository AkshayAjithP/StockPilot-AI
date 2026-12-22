import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.services.audit_service import record_audit_event
from app.models import (
    Company,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryBalance,
    PO_ADMIN_ROLES,
    Product,
    PurchaseOrder,
    PurchaseOrderHistory,
    PurchaseOrderLine,
    PurchaseOrderSequence,
    StockLedgerEntry,
    Supplier,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.purchase_orders import (
    GoodsReceiptCreateIn,
    GoodsReceiptLineOut,
    GoodsReceiptOut,
    IncomingReconciliationItemOut,
    IncomingReconciliationResultOut,
    PaginatedPOResponse,
    PORefProductOut,
    PORefSupplierOut,
    PORefUserOut,
    PORefWarehouseOut,
    ProductPriceHistoryItemOut,
    PurchaseHistorySummaryOut,
    PurchaseOrderCreateIn,
    PurchaseOrderDetailOut,
    PurchaseOrderHistoryOut,
    PurchaseOrderLineIn,
    PurchaseOrderLineOut,
    PurchaseOrderListItemOut,
    PurchaseOrderUpdateIn,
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

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")
ZERO2 = Decimal("0.00")
ZERO4 = Decimal("0.0000")
HUNDRED = Decimal("100")


class POError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class PONotFoundError(POError):
    def __init__(self, message: str = "Purchase order not found.") -> None:
        super().__init__(message, status_code=404)


class POConflictError(POError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


class POValidationError(POError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class POForbiddenError(POError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


def _fmt2(val: Decimal | None) -> str:
    return f"{Decimal(val if val is not None else ZERO2).quantize(Q2, rounding=ROUND_HALF_UP):.2f}"


def _fmt4(val: Decimal | None) -> str:
    return f"{Decimal(val if val is not None else ZERO4).quantize(Q4, rounding=ROUND_HALF_UP):.4f}"


def _fmt6(val: Decimal | None) -> str:
    return f"{Decimal(val if val is not None else Decimal('0')).quantize(Q6, rounding=ROUND_HALF_UP):.6f}"


def _user_ref(user: User | None) -> PORefUserOut | None:
    if user is None:
        return None
    return PORefUserOut(id=user.id, full_name=user.full_name, email=user.email)


def _supplier_ref(supplier: Supplier) -> PORefSupplierOut:
    return PORefSupplierOut(
        id=supplier.id,
        code=supplier.code,
        name=supplier.name,
        email=supplier.email,
        phone=supplier.phone,
    )


def _warehouse_ref(warehouse: Warehouse) -> PORefWarehouseOut:
    return PORefWarehouseOut(id=warehouse.id, code=warehouse.code, name=warehouse.name)


def _product_ref(product: Product) -> PORefProductOut:
    return PORefProductOut(
        id=product.id,
        sku=product.sku,
        name=product.name,
        unit_of_measure=product.unit_of_measure,
    )


def _validate_warehouse_scope(
    warehouse_id: uuid.UUID,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> None:
    if allowed_warehouse_ids is not None and warehouse_id not in set(allowed_warehouse_ids):
        raise PONotFoundError("Purchase order or warehouse not found.")


def _next_sequence_number(db: Session, company_id: uuid.UUID, *, kind: str) -> str:
    """Safely allocate a unique sequential PO or GRN number per company under concurrency."""
    now = _utc_now()
    values = {
        "company_id": company_id,
        "po_next_number": 1,
        "grn_next_number": 1,
        "updated_at": now,
    }
    if _is_postgres(db):
        stmt = (
            pg_insert(PurchaseOrderSequence)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["company_id"])
        )
    else:
        stmt = (
            sqlite_insert(PurchaseOrderSequence)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["company_id"])
        )
    db.execute(stmt)
    db.flush()

    lock_stmt = (
        select(PurchaseOrderSequence)
        .where(PurchaseOrderSequence.company_id == company_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lock_stmt = lock_stmt.with_for_update()
    seq = db.execute(lock_stmt).scalar_one()

    if kind == "PO":
        defaults = get_effective_company_defaults(db, company_id)
        num = seq.po_next_number
        seq.po_next_number = num + 1
        seq.updated_at = now
        db.flush()
        return f"{defaults.purchase_order_prefix}-{num:06d}"
    num = seq.grn_next_number
    seq.grn_next_number = num + 1
    seq.updated_at = now
    db.flush()
    return f"GRN-{num:06d}"


def _calculate_line_amounts(
    *,
    ordered_qty: Decimal,
    unit_price: Decimal,
    discount_type: str,
    discount_value: Decimal,
    tax_percent: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Return (discount_amount, line_subtotal, tax_amount, line_total) using ROUND_HALF_UP."""
    gross = (ordered_qty * unit_price).quantize(Q2, rounding=ROUND_HALF_UP)

    if discount_type == "NONE":
        discount_amount = ZERO2
    elif discount_type == "PERCENT":
        if discount_value > HUNDRED:
            raise POValidationError("Percentage discount cannot exceed 100%.")
        discount_amount = (gross * discount_value / HUNDRED).quantize(Q2, rounding=ROUND_HALF_UP)
    elif discount_type == "AMOUNT":
        if discount_value > gross:
            raise POValidationError("Discount amount cannot exceed the gross line amount.")
        discount_amount = discount_value.quantize(Q2, rounding=ROUND_HALF_UP)
    else:
        raise POValidationError(f"Unsupported discount_type '{discount_type}'.")

    line_subtotal = (gross - discount_amount).quantize(Q2, rounding=ROUND_HALF_UP)
    tax_amount = (line_subtotal * tax_percent / HUNDRED).quantize(Q2, rounding=ROUND_HALF_UP)
    line_total = (line_subtotal + tax_amount).quantize(Q2, rounding=ROUND_HALF_UP)
    return discount_amount, line_subtotal, tax_amount, line_total


def _validate_and_prepare_lines(
    db: Session,
    *,
    company_id: uuid.UUID,
    line_inputs: list[PurchaseOrderLineIn],
) -> tuple[list[dict], Decimal, Decimal, Decimal, Decimal]:
    product_ids = [ln.product_id for ln in line_inputs]
    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(
                Product.company_id == company_id,
                Product.id.in_(product_ids),
            )
        ).all()
    }

    prepared: list[dict] = []
    header_subtotal = ZERO2
    header_discount = ZERO2
    header_tax = ZERO2
    header_grand = ZERO2

    for idx, ln in enumerate(line_inputs, start=1):
        product = products.get(ln.product_id)
        if product is None:
            raise PONotFoundError(f"Product {ln.product_id} was not found in this company.")
        if not product.is_active:
            raise POValidationError(f"Product '{product.sku}' is inactive and cannot be ordered.")

        ordered_qty = Decimal(ln.ordered_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        unit_price = Decimal(ln.unit_price).quantize(Q6, rounding=ROUND_HALF_UP)
        discount_value = Decimal(ln.discount_value).quantize(Q4, rounding=ROUND_HALF_UP)
        tax_percent = Decimal(ln.tax_percent).quantize(Q4, rounding=ROUND_HALF_UP)

        try:
            _validate_discrete_quantity(ordered_qty, product.unit_of_measure)
        except Exception as exc:
            raise POValidationError(str(exc)) from exc

        discount_amount, line_subtotal, tax_amount, line_total = _calculate_line_amounts(
            ordered_qty=ordered_qty,
            unit_price=unit_price,
            discount_type=ln.discount_type,
            discount_value=discount_value,
            tax_percent=tax_percent,
        )

        header_discount += discount_amount
        header_subtotal += line_subtotal
        header_tax += tax_amount
        header_grand += line_total

        prepared.append(
            {
                "line_number": idx,
                "product_id": product.id,
                "uom": product.unit_of_measure,
                "ordered_qty": ordered_qty,
                "unit_price": unit_price,
                "discount_type": ln.discount_type,
                "discount_value": discount_value if ln.discount_type != "NONE" else ZERO4,
                "discount_amount": discount_amount,
                "tax_percent": tax_percent,
                "line_subtotal": line_subtotal,
                "tax_amount": tax_amount,
                "line_total": line_total,
                "notes": ln.notes.strip() if ln.notes else None,
            }
        )

    return (
        prepared,
        header_subtotal.quantize(Q2, rounding=ROUND_HALF_UP),
        header_discount.quantize(Q2, rounding=ROUND_HALF_UP),
        header_tax.quantize(Q2, rounding=ROUND_HALF_UP),
        header_grand.quantize(Q2, rounding=ROUND_HALF_UP),
    )


def _validate_po_header_entities(
    db: Session,
    *,
    company_id: uuid.UUID,
    supplier_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    po_date: date,
    expected_delivery_date: date | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> tuple[Company, Supplier, Warehouse]:
    company = db.scalar(select(Company).where(Company.id == company_id))
    if company is None:
        raise PONotFoundError("Company not found.")
    if not company.is_active:
        raise POValidationError("Cannot perform purchase order operations for a deactivated company.")

    _validate_warehouse_scope(warehouse_id, allowed_warehouse_ids)

    warehouse = db.scalar(
        select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.company_id == company_id)
    )
    if warehouse is None:
        raise PONotFoundError("Warehouse not found.")
    if not warehouse.is_active:
        raise POValidationError(f"Warehouse '{warehouse.code}' is inactive.")

    supplier = db.scalar(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.company_id == company_id)
    )
    if supplier is None:
        raise PONotFoundError("Supplier not found.")
    if not supplier.is_active:
        raise POValidationError(f"Supplier '{supplier.code}' is inactive.")

    if expected_delivery_date is not None and expected_delivery_date < po_date:
        raise POValidationError("Expected delivery date cannot be earlier than PO date.")

    return company, supplier, warehouse


def _append_history(
    db: Session,
    *,
    po: PurchaseOrder,
    action: str,
    from_status: str | None,
    to_status: str,
    actor_id: uuid.UUID,
    remarks: str | None = None,
) -> None:
    db.add(
        PurchaseOrderHistory(
            company_id=po.company_id,
            purchase_order_id=po.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            remarks=remarks.strip() if remarks else None,
            created_at=_utc_now(),
        )
    )


def _line_remaining_qty(line: PurchaseOrderLine) -> Decimal:
    rem = Decimal(line.ordered_qty) - Decimal(line.received_accepted_qty) - Decimal(line.received_rejected_qty)
    return max(ZERO4, rem).quantize(Q4, rounding=ROUND_HALF_UP)


def _build_receipt_out(receipt: GoodsReceipt, *, po_number: str, replayed: bool = False) -> GoodsReceiptOut:
    return GoodsReceiptOut(
        id=receipt.id,
        company_id=receipt.company_id,
        purchase_order_id=receipt.purchase_order_id,
        po_number=po_number,
        warehouse=_warehouse_ref(receipt.warehouse),
        receipt_number=receipt.receipt_number,
        receipt_date=_ensure_utc(receipt.receipt_date),
        status=receipt.status,  # type: ignore[arg-type]
        notes=receipt.notes,
        received_by=_user_ref(receipt.received_by),  # type: ignore[arg-type]
        over_receive_override=receipt.over_receive_override,
        over_receive_reason=receipt.over_receive_reason,
        override_by=_user_ref(receipt.override_by),
        override_at=_ensure_utc(receipt.override_at) if receipt.override_at else None,
        created_at=_ensure_utc(receipt.created_at),
        replayed=replayed,
        lines=[
            GoodsReceiptLineOut(
                id=ln.id,
                purchase_order_line_id=ln.purchase_order_line_id,
                product=_product_ref(ln.product),
                accepted_qty=_fmt4(ln.accepted_qty),
                rejected_qty=_fmt4(ln.rejected_qty),
                rejection_reason=ln.rejection_reason,
                remarks=ln.remarks,
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in receipt.lines
        ],
    )


def _build_po_list_item(po: PurchaseOrder) -> PurchaseOrderListItemOut:
    total_ordered = ZERO4
    total_received = ZERO4
    total_outstanding = ZERO4
    for ln in po.lines:
        ord_q = Decimal(ln.ordered_qty)
        rec_q = Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)
        total_ordered += ord_q
        total_received += rec_q
        if po.status in ("APPROVED", "PARTIALLY_RECEIVED", "DRAFT", "SUBMITTED"):
            total_outstanding += max(ZERO4, ord_q - rec_q)

    return PurchaseOrderListItemOut(
        id=po.id,
        company_id=po.company_id,
        po_number=po.po_number,
        supplier=_supplier_ref(po.supplier),
        warehouse=_warehouse_ref(po.warehouse),
        po_date=po.po_date,
        expected_delivery_date=po.expected_delivery_date,
        currency_code=po.currency_code,
        status=po.status,  # type: ignore[arg-type]
        subtotal_amount=_fmt2(po.subtotal_amount),
        discount_amount=_fmt2(po.discount_amount),
        tax_amount=_fmt2(po.tax_amount),
        grand_total=_fmt2(po.grand_total),
        total_ordered_qty=_fmt4(total_ordered),
        total_received_qty=_fmt4(total_received),
        total_outstanding_qty=_fmt4(total_outstanding),
        line_count=len(po.lines),
        created_by=_user_ref(po.created_by),  # type: ignore[arg-type]
        approved_by=_user_ref(po.approved_by),
        approved_at=_ensure_utc(po.approved_at) if po.approved_at else None,
        created_at=_ensure_utc(po.created_at),
        updated_at=_ensure_utc(po.updated_at),
    )


def _build_po_detail(po: PurchaseOrder) -> PurchaseOrderDetailOut:
    base = _build_po_list_item(po)
    return PurchaseOrderDetailOut(
        **base.model_dump(),
        notes=po.notes,
        terms=po.terms,
        cancel_reason=po.cancel_reason,
        submitted_by=_user_ref(po.submitted_by),
        submitted_at=_ensure_utc(po.submitted_at) if po.submitted_at else None,
        cancelled_by=_user_ref(po.cancelled_by),
        cancelled_at=_ensure_utc(po.cancelled_at) if po.cancelled_at else None,
        lines=[
            PurchaseOrderLineOut(
                id=ln.id,
                line_number=ln.line_number,
                product=_product_ref(ln.product),
                uom=ln.uom,
                ordered_qty=_fmt4(ln.ordered_qty),
                unit_price=_fmt6(ln.unit_price),
                discount_type=ln.discount_type,  # type: ignore[arg-type]
                discount_value=_fmt4(ln.discount_value),
                discount_amount=_fmt2(ln.discount_amount),
                tax_percent=_fmt4(ln.tax_percent),
                line_subtotal=_fmt2(ln.line_subtotal),
                tax_amount=_fmt2(ln.tax_amount),
                line_total=_fmt2(ln.line_total),
                received_accepted_qty=_fmt4(ln.received_accepted_qty),
                received_rejected_qty=_fmt4(ln.received_rejected_qty),
                remaining_qty=_fmt4(_line_remaining_qty(ln)),
                notes=ln.notes,
            )
            for ln in po.lines
        ],
        history=[
            PurchaseOrderHistoryOut(
                id=h.id,
                action=h.action,
                from_status=h.from_status,
                to_status=h.to_status,
                actor=_user_ref(h.actor),  # type: ignore[arg-type]
                remarks=h.remarks,
                created_at=_ensure_utc(h.created_at),
            )
            for h in po.history
        ],
        goods_receipts=[
            _build_receipt_out(gr, po_number=po.po_number)
            for gr in po.goods_receipts
        ],
    )


def _po_detail_query(po_id: uuid.UUID):
    return (
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .options(
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.warehouse),
            joinedload(PurchaseOrder.created_by),
            joinedload(PurchaseOrder.submitted_by),
            joinedload(PurchaseOrder.approved_by),
            joinedload(PurchaseOrder.cancelled_by),
            selectinload(PurchaseOrder.lines).joinedload(PurchaseOrderLine.product),
            selectinload(PurchaseOrder.history).joinedload(PurchaseOrderHistory.actor),
            selectinload(PurchaseOrder.goods_receipts).options(
                joinedload(GoodsReceipt.warehouse),
                joinedload(GoodsReceipt.received_by),
                joinedload(GoodsReceipt.override_by),
                selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
            ),
        )
    )


def _load_scoped_po_for_read(
    db: Session,
    *,
    po_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> PurchaseOrder:
    po = db.execute(_po_detail_query(po_id)).unique().scalar_one_or_none()
    if po is None:
        raise PONotFoundError("Purchase order not found.")
    if company_id is not None and po.company_id != company_id:
        raise PONotFoundError("Purchase order not found.")
    _validate_warehouse_scope(po.warehouse_id, allowed_warehouse_ids)
    return po


def _lock_po_row(
    db: Session,
    *,
    po_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> PurchaseOrder:
    stmt = (
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    po = db.execute(stmt).scalar_one_or_none()
    if po is None:
        raise PONotFoundError("Purchase order not found.")
    if company_id is not None and po.company_id != company_id:
        raise PONotFoundError("Purchase order not found.")
    _validate_warehouse_scope(po.warehouse_id, allowed_warehouse_ids)
    return po


def create_purchase_order(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: PurchaseOrderCreateIn,
    actor: User,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> PurchaseOrderDetailOut:
    _validate_po_header_entities(
        db,
        company_id=company_id,
        supplier_id=payload.supplier_id,
        warehouse_id=payload.warehouse_id,
        po_date=payload.po_date,
        expected_delivery_date=payload.expected_delivery_date,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    prepared_lines, subtotal, discount, tax, grand = _validate_and_prepare_lines(
        db, company_id=company_id, line_inputs=payload.lines
    )

    try:
        po_number = _next_sequence_number(db, company_id, kind="PO")
        now = _utc_now()
        po = PurchaseOrder(
            company_id=company_id,
            supplier_id=payload.supplier_id,
            warehouse_id=payload.warehouse_id,
            po_number=po_number,
            po_date=payload.po_date,
            expected_delivery_date=payload.expected_delivery_date,
            currency_code=(
                payload.currency_code
                or get_effective_company_defaults(db, company_id).base_currency
            ),
            status="DRAFT",
            notes=payload.notes.strip() if payload.notes else None,
            terms=payload.terms.strip() if payload.terms else None,
            subtotal_amount=subtotal,
            discount_amount=discount,
            tax_amount=tax,
            grand_total=grand,
            created_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(po)
        db.flush()

        for ln in prepared_lines:
            db.add(
                PurchaseOrderLine(
                    company_id=company_id,
                    purchase_order_id=po.id,
                    **ln,
                )
            )
        _append_history(
            db,
            po=po,
            action="CREATED",
            from_status=None,
            to_status="DRAFT",
            actor_id=actor.id,
            remarks=f"Created draft PO {po_number}.",
        )
        record_audit_event(
            db,
            action="purchase_order.created",
            entity_type="purchase_order",
            entity_id=po.id,
            entity_label=po.po_number,
            actor=actor,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            changes={"after": {"status": po.status, "grand_total": str(po.grand_total)}},
            metadata={"po_number": po.po_number, "line_count": len(prepared_lines)},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise POConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise POConflictError("Could not create purchase order due to a database constraint conflict.") from exc

    loaded = db.execute(_po_detail_query(po.id)).unique().scalar_one()
    return _build_po_detail(loaded)


def update_draft_purchase_order(
    db: Session,
    *,
    po_id: uuid.UUID,
    payload: PurchaseOrderUpdateIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> PurchaseOrderDetailOut:
    po = _lock_po_row(
        db,
        po_id=po_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    if po.status != "DRAFT":
        raise POConflictError("Only Draft purchase orders can be edited.")

    if actor.role == UserRole.WAREHOUSE_MANAGER.value and po.created_by_id != actor.id:
        raise POForbiddenError("Warehouse Managers can only edit draft purchase orders they created.")

    new_supplier_id = payload.supplier_id if payload.supplier_id is not None else po.supplier_id
    new_warehouse_id = payload.warehouse_id if payload.warehouse_id is not None else po.warehouse_id
    new_po_date = payload.po_date if payload.po_date is not None else po.po_date
    new_expected_date = (
        payload.expected_delivery_date
        if "expected_delivery_date" in payload.model_fields_set
        else po.expected_delivery_date
    )

    _validate_po_header_entities(
        db,
        company_id=po.company_id,
        supplier_id=new_supplier_id,
        warehouse_id=new_warehouse_id,
        po_date=new_po_date,
        expected_delivery_date=new_expected_date,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    try:
        po.supplier_id = new_supplier_id
        po.warehouse_id = new_warehouse_id
        po.po_date = new_po_date
        po.expected_delivery_date = new_expected_date
        if payload.currency_code is not None:
            po.currency_code = payload.currency_code
        if "notes" in payload.model_fields_set:
            po.notes = payload.notes.strip() if payload.notes else None
        if "terms" in payload.model_fields_set:
            po.terms = payload.terms.strip() if payload.terms else None

        if payload.lines is not None:
            prepared_lines, subtotal, discount, tax, grand = _validate_and_prepare_lines(
                db, company_id=po.company_id, line_inputs=payload.lines
            )
            existing_lines = list(
                db.scalars(
                    select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id)
                ).all()
            )
            for old_ln in existing_lines:
                db.delete(old_ln)
            db.flush()
            for ln in prepared_lines:
                db.add(
                    PurchaseOrderLine(
                        company_id=po.company_id,
                        purchase_order_id=po.id,
                        **ln,
                    )
                )
            po.subtotal_amount = subtotal
            po.discount_amount = discount
            po.tax_amount = tax
            po.grand_total = grand

        po.updated_at = _utc_now()
        _append_history(
            db,
            po=po,
            action="UPDATED",
            from_status="DRAFT",
            to_status="DRAFT",
            actor_id=actor.id,
            remarks="Updated draft purchase order.",
        )
        record_audit_event(
            db,
            action="purchase_order.updated",
            entity_type="purchase_order",
            entity_id=po.id,
            entity_label=po.po_number,
            actor=actor,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            changes={"after": {"status": po.status, "grand_total": str(po.grand_total)}},
            metadata={"po_number": po.po_number},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise POConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise POConflictError("Could not update purchase order due to a constraint conflict.") from exc

    loaded = db.execute(_po_detail_query(po.id)).unique().scalar_one()
    return _build_po_detail(loaded)


def submit_purchase_order(
    db: Session,
    *,
    po_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    remarks: str | None = None,
) -> PurchaseOrderDetailOut:
    po = _lock_po_row(
        db,
        po_id=po_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    if po.status != "DRAFT":
        raise POConflictError(f"Cannot submit a purchase order in '{po.status}' status.")

    line_count = db.scalar(
        select(func.count(PurchaseOrderLine.id)).where(PurchaseOrderLine.purchase_order_id == po.id)
    ) or 0
    if line_count == 0:
        raise POValidationError("Purchase order must have at least one line before submitting.")

    now = _utc_now()
    po.status = "SUBMITTED"
    po.submitted_by_id = actor.id
    po.submitted_at = now
    po.updated_at = now
    _append_history(
        db,
        po=po,
        action="SUBMITTED",
        from_status="DRAFT",
        to_status="SUBMITTED",
        actor_id=actor.id,
        remarks=remarks or "Submitted for approval.",
    )
    record_audit_event(
        db,
        action="purchase_order.submitted",
        entity_type="purchase_order",
        entity_id=po.id,
        entity_label=po.po_number,
        actor=actor,
        company_id=po.company_id,
        warehouse_id=po.warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "SUBMITTED"}},
        metadata={"po_number": po.po_number, "remarks": remarks},
        commit=False,
    )
    db.commit()
    loaded = db.execute(_po_detail_query(po.id)).unique().scalar_one()
    return _build_po_detail(loaded)


def approve_purchase_order(
    db: Session,
    *,
    po_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    remarks: str | None = None,
) -> PurchaseOrderDetailOut:
    if actor.role not in PO_ADMIN_ROLES:
        raise POForbiddenError("Only Super Admin or Company Admin can approve purchase orders.")

    po = _lock_po_row(
        db,
        po_id=po_id,
        company_id=company_id,
        allowed_warehouse_ids=None,
    )
    if po.status != "SUBMITTED":
        raise POConflictError(f"Only Submitted purchase orders can be approved (current: '{po.status}').")

    lines = list(
        db.scalars(
            select(PurchaseOrderLine)
            .where(PurchaseOrderLine.purchase_order_id == po.id)
            .order_by(PurchaseOrderLine.product_id.asc())
        ).all()
    )
    if not lines:
        raise POValidationError("Cannot approve a purchase order without lines.")

    # Aggregate incoming qty per product in case the same product appears on multiple lines.
    incoming_by_product: dict[uuid.UUID, Decimal] = {}
    for ln in lines:
        incoming_by_product[ln.product_id] = (
            incoming_by_product.get(ln.product_id, ZERO4) + Decimal(ln.ordered_qty)
        ).quantize(Q4, rounding=ROUND_HALF_UP)

    try:
        now = _utc_now()
        # Deterministic lock order by (warehouse_id, product_id).
        for product_id in sorted(incoming_by_product.keys(), key=str):
            balance = _lock_balance_row(
                db,
                company_id=po.company_id,
                warehouse_id=po.warehouse_id,
                product_id=product_id,
            )
            balance.incoming_qty = (
                Decimal(balance.incoming_qty) + incoming_by_product[product_id]
            ).quantize(Q4, rounding=ROUND_HALF_UP)
            balance.updated_at = now

        po.status = "APPROVED"
        po.approved_by_id = actor.id
        po.approved_at = now
        po.updated_at = now
        _append_history(
            db,
            po=po,
            action="APPROVED",
            from_status="SUBMITTED",
            to_status="APPROVED",
            actor_id=actor.id,
            remarks=remarks or "Approved purchase order and reserved incoming quantity.",
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            event_type="PO_STATUS",
            severity="INFO",
            title=f"Purchase Order approved: {po.po_number}",
            message=f"Purchase Order {po.po_number} is approved and ready for goods receipt.",
            entity_type="purchase_order",
            entity_id=po.id,
            dedupe_key=f"po_approved:{po.id}",
        )
        record_audit_event(
            db,
            action="purchase_order.approved",
            entity_type="purchase_order",
            entity_id=po.id,
            entity_label=po.po_number,
            actor=actor,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            changes={"before": {"status": "SUBMITTED"}, "after": {"status": "APPROVED"}},
            metadata={"po_number": po.po_number, "remarks": remarks},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise POConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise POConflictError("Could not approve purchase order due to a database constraint conflict.") from exc

    loaded = db.execute(_po_detail_query(po.id)).unique().scalar_one()
    return _build_po_detail(loaded)


def cancel_purchase_order(
    db: Session,
    *,
    po_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    reason: str,
) -> PurchaseOrderDetailOut:
    if actor.role not in PO_ADMIN_ROLES:
        raise POForbiddenError("Only Super Admin or Company Admin can cancel purchase orders.")

    po = _lock_po_row(
        db,
        po_id=po_id,
        company_id=company_id,
        allowed_warehouse_ids=None,
    )
    if po.status == "FULLY_RECEIVED":
        raise POConflictError("Fully received purchase orders cannot be cancelled.")
    if po.status == "CANCELLED":
        raise POConflictError("Purchase order is already cancelled.")

    prev_status = po.status
    now = _utc_now()

    try:
        # Release remaining outstanding incoming quantity for approved / partially received POs.
        if prev_status in ("APPROVED", "PARTIALLY_RECEIVED"):
            lines = list(
                db.scalars(
                    select(PurchaseOrderLine)
                    .where(PurchaseOrderLine.purchase_order_id == po.id)
                    .order_by(PurchaseOrderLine.product_id.asc())
                ).all()
            )
            release_by_product: dict[uuid.UUID, Decimal] = {}
            for ln in lines:
                rem = _line_remaining_qty(ln)
                if rem > ZERO4:
                    release_by_product[ln.product_id] = (
                        release_by_product.get(ln.product_id, ZERO4) + rem
                    ).quantize(Q4, rounding=ROUND_HALF_UP)

            for product_id in sorted(release_by_product.keys(), key=str):
                balance = _lock_balance_row(
                    db,
                    company_id=po.company_id,
                    warehouse_id=po.warehouse_id,
                    product_id=product_id,
                )
                new_incoming = Decimal(balance.incoming_qty) - release_by_product[product_id]
                balance.incoming_qty = max(ZERO4, new_incoming).quantize(Q4, rounding=ROUND_HALF_UP)
                balance.updated_at = now

        po.status = "CANCELLED"
        po.cancel_reason = reason.strip()
        po.cancelled_by_id = actor.id
        po.cancelled_at = now
        po.updated_at = now
        _append_history(
            db,
            po=po,
            action="CANCELLED",
            from_status=prev_status,
            to_status="CANCELLED",
            actor_id=actor.id,
            remarks=reason.strip(),
        )
        record_audit_event(
            db,
            action="purchase_order.cancelled",
            entity_type="purchase_order",
            entity_id=po.id,
            entity_label=po.po_number,
            actor=actor,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            changes={"before": {"status": prev_status}, "after": {"status": "CANCELLED"}},
            metadata={"po_number": po.po_number, "reason": reason.strip()},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise POConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise POConflictError("Could not cancel purchase order due to a database constraint conflict.") from exc

    loaded = db.execute(_po_detail_query(po.id)).unique().scalar_one()
    return _build_po_detail(loaded)


def _find_goods_receipt_replay(
    db: Session,
    *,
    company_id: uuid.UUID,
    po_number: str,
    idempotency_key: str,
    fingerprint: str,
) -> GoodsReceiptOut | None:
    existing = db.execute(
        select(GoodsReceipt)
        .where(
            GoodsReceipt.company_id == company_id,
            GoodsReceipt.idempotency_key == idempotency_key,
        )
        .options(
            joinedload(GoodsReceipt.warehouse),
            joinedload(GoodsReceipt.received_by),
            joinedload(GoodsReceipt.override_by),
            selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
        )
    ).unique().scalar_one_or_none()
    if existing is None:
        return None
    if existing.request_fingerprint != fingerprint:
        raise POConflictError("Idempotency-Key was already used with a different goods receipt payload.")
    return _build_receipt_out(existing, po_number=po_number, replayed=True)


def post_goods_receipt(
    db: Session,
    *,
    po_id: uuid.UUID,
    payload: GoodsReceiptCreateIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    header_idempotency_key: str | None = None,
) -> GoodsReceiptOut:
    po = _lock_po_row(
        db,
        po_id=po_id,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    idem_key = _normalize_idempotency_key(header_idempotency_key or payload.idempotency_key)
    receipt_date = _ensure_utc(payload.receipt_date) if payload.receipt_date else _utc_now()
    canonical_payload = {
        "po_id": str(po.id),
        "lines": sorted(
            [
                {
                    "line_id": str(ln.purchase_order_line_id),
                    "accepted": _fmt4(Decimal(ln.accepted_qty)),
                    "rejected": _fmt4(Decimal(ln.rejected_qty)),
                    "rejection_reason": (ln.rejection_reason or "").strip(),
                }
                for ln in payload.lines
            ],
            key=lambda x: x["line_id"],
        ),
        "over_receive_override": payload.over_receive_override,
        "over_receive_reason": (payload.over_receive_reason or "").strip(),
    }
    fingerprint = _compute_fingerprint(canonical_payload)

    if idem_key is not None:
        replay = _find_goods_receipt_replay(
            db,
            company_id=po.company_id,
            po_number=po.po_number,
            idempotency_key=idem_key,
            fingerprint=fingerprint,
        )
        if replay is not None:
            return replay

    if po.status not in ("APPROVED", "PARTIALLY_RECEIVED"):
        raise POConflictError(
            f"Goods can only be received for Approved or Partially Received POs (current: '{po.status}')."
        )

    # Lock PO lines deterministically (no outer join so PostgreSQL FOR UPDATE succeeds).
    po_lines_stmt = (
        select(PurchaseOrderLine)
        .where(PurchaseOrderLine.purchase_order_id == po.id)
        .order_by(PurchaseOrderLine.product_id.asc(), PurchaseOrderLine.id.asc())
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        po_lines_stmt = po_lines_stmt.with_for_update()
    po_lines = list(db.scalars(po_lines_stmt).all())
    po_lines_by_id = {ln.id: ln for ln in po_lines}

    seen_line_ids: set[uuid.UUID] = set()
    over_receiving_detected = False
    validated_lines: list[tuple[PurchaseOrderLine, Decimal, Decimal, str | None, str | None]] = []
    tracking_by_po_line: dict[uuid.UUID, GoodsReceiptLineIn] = {}

    for req_ln in payload.lines:
        if req_ln.purchase_order_line_id in seen_line_ids:
            raise POValidationError("Duplicate purchase_order_line_id in goods receipt payload.")
        seen_line_ids.add(req_ln.purchase_order_line_id)

        po_line = po_lines_by_id.get(req_ln.purchase_order_line_id)
        if po_line is None:
            raise PONotFoundError(
                f"Purchase order line {req_ln.purchase_order_line_id} does not belong to this PO."
            )

        accepted = Decimal(req_ln.accepted_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        rejected = Decimal(req_ln.rejected_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        total_rec = (accepted + rejected).quantize(Q4, rounding=ROUND_HALF_UP)

        if accepted < ZERO4 or rejected < ZERO4:
            raise POValidationError("Accepted and rejected quantities cannot be negative.")
        if total_rec <= ZERO4:
            raise POValidationError(
                f"Line {po_line.line_number}: at least one of accepted or rejected quantity must be greater than zero."
            )
        if rejected > ZERO4 and not (req_ln.rejection_reason and req_ln.rejection_reason.strip()):
            raise POValidationError(
                f"Line {po_line.line_number}: rejection_reason is required when rejected quantity is greater than zero."
            )

        try:
            if accepted > ZERO4:
                _validate_discrete_quantity(accepted, po_line.uom)
            if rejected > ZERO4:
                _validate_discrete_quantity(rejected, po_line.uom)
        except Exception as exc:
            raise POValidationError(str(exc)) from exc

        remaining = _line_remaining_qty(po_line)
        if total_rec > remaining:
            over_receiving_detected = True

        validated_lines.append(
            (
                po_line,
                accepted,
                rejected,
                req_ln.rejection_reason.strip() if req_ln.rejection_reason else None,
                req_ln.remarks.strip() if req_ln.remarks else None,
            )
        )
        tracking_by_po_line[po_line.id] = req_ln

    override_used = False
    if over_receiving_detected:
        if actor.role not in PO_ADMIN_ROLES:
            raise POForbiddenError(
                "Received quantity exceeds remaining PO quantity. Only Super Admin or Company Admin can override over-receiving."
            )
        if not payload.over_receive_override:
            raise POConflictError(
                "Received quantity exceeds remaining PO quantity. Explicit over-receive override and reason are required."
            )
        if not (payload.over_receive_reason and payload.over_receive_reason.strip()):
            raise POValidationError("A mandatory reason is required to override over-receiving.")
        override_used = True

    try:
        now = _utc_now()
        receipt_number = _next_sequence_number(db, po.company_id, kind="GRN")
        receipt = GoodsReceipt(
            company_id=po.company_id,
            purchase_order_id=po.id,
            warehouse_id=po.warehouse_id,
            receipt_number=receipt_number,
            receipt_date=receipt_date,
            status="POSTED",
            notes=payload.notes.strip() if payload.notes else None,
            received_by_id=actor.id,
            idempotency_key=idem_key,
            request_fingerprint=fingerprint if idem_key else None,
            over_receive_override=override_used,
            over_receive_reason=payload.over_receive_reason.strip() if override_used and payload.over_receive_reason else None,
            override_by_id=actor.id if override_used else None,
            override_at=now if override_used else None,
            created_at=now,
        )
        db.add(receipt)
        db.flush()

        # Lock inventory balances in deterministic (warehouse_id, product_id) order.
        unique_product_ids = sorted({vl[0].product_id for vl in validated_lines}, key=str)
        locked_balances: dict[uuid.UUID, InventoryBalance] = {
            pid: _lock_balance_row(
                db,
                company_id=po.company_id,
                warehouse_id=po.warehouse_id,
                product_id=pid,
            )
            for pid in unique_product_ids
        }

        for po_line, accepted, rejected, rej_reason, remarks in validated_lines:
            balance = locked_balances[po_line.product_id]
            prev_on_hand = Decimal(balance.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_reserved = Decimal(balance.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            total_received_line = (accepted + rejected).quantize(Q4, rounding=ROUND_HALF_UP)

            # On-hand increases ONLY by accepted quantity.
            new_on_hand = (prev_on_hand + accepted).quantize(Q4, rounding=ROUND_HALF_UP)
            # Incoming decreases by accepted + rejected, clamped to >= 0 on over-receive.
            new_incoming = max(ZERO4, Decimal(balance.incoming_qty) - total_received_line).quantize(
                Q4, rounding=ROUND_HALF_UP
            )

            balance.on_hand_qty = new_on_hand
            balance.incoming_qty = new_incoming
            balance.updated_at = now

            ledger_entry_id: uuid.UUID | None = None
            if accepted > ZERO4:
                ledger_entry = StockLedgerEntry(
                    company_id=po.company_id,
                    warehouse_id=po.warehouse_id,
                    product_id=po_line.product_id,
                    movement_type="PURCHASE_RECEIPT",
                    quantity_delta=accepted,
                    previous_on_hand=prev_on_hand,
                    new_on_hand=new_on_hand,
                    previous_reserved=prev_reserved,
                    new_reserved=prev_reserved,
                    reference_type="goods_receipt",
                    reference_id=receipt.id,
                    idempotency_key=f"grn:{receipt.id}:{po_line.id}",
                    reason_code="PURCHASE_RECEIPT",
                    remarks=remarks or f"Received against {po.po_number} ({receipt_number})",
                    transaction_date=receipt_date,
                    created_by_id=actor.id,
                    created_at=now,
                )
                db.add(ledger_entry)
                db.flush()
                ledger_entry_id = ledger_entry.id
                from app.services.valuation_service import apply_incoming_cost
                apply_incoming_cost(
                    db,
                    company_id=po.company_id,
                    warehouse_id=po.warehouse_id,
                    product_id=po_line.product_id,
                    existing_qty=prev_on_hand,
                    received_qty=accepted,
                    unit_cost=po_line.unit_price,
                    movement_type="PURCHASE_RECEIPT",
                    stock_ledger_entry_id=ledger_entry.id,
                    source_reference=receipt_number,
                    idempotency_key=f"val:grn:{receipt.id}:{po_line.id}",
                    actor=actor,
                    currency=po.currency_code,
                )

            req_tr = tracking_by_po_line.get(po_line.id)
            tr_batch_num = req_tr.batch_number.strip().upper() if req_tr and req_tr.batch_number and req_tr.batch_number.strip() else None
            tr_mfg = req_tr.manufacturing_date if req_tr else None
            tr_exp = req_tr.expiry_date if req_tr else None
            tr_serials = req_tr.serial_numbers if req_tr else None
            tr_bin_id = req_tr.bin_id if req_tr else None
            if accepted > ZERO4 and (tr_batch_num or tr_serials or tr_bin_id):
                from app.services.tracking_integration_service import (
                    allocate_to_bin,
                    dump_serials_json,
                    receive_into_batch,
                    receive_serials,
                )
                batch_obj = receive_into_batch(
                    db,
                    company_id=po.company_id,
                    warehouse_id=po.warehouse_id,
                    product_id=po_line.product_id,
                    qty=accepted,
                    batch_number=tr_batch_num,
                    manufacturing_date=tr_mfg,
                    expiry_date=tr_exp,
                )
                if tr_serials:
                    receive_serials(
                        db,
                        company_id=po.company_id,
                        warehouse_id=po.warehouse_id,
                        product_id=po_line.product_id,
                        serial_numbers=tr_serials,
                        batch_id=batch_obj.id if batch_obj is not None else None,
                    )
                if tr_bin_id is not None:
                    allocate_to_bin(
                        db,
                        company_id=po.company_id,
                        warehouse_id=po.warehouse_id,
                        bin_id=tr_bin_id,
                        product_id=po_line.product_id,
                        qty=accepted,
                    )
                tr_serials_json = dump_serials_json(tr_serials)
            else:
                tr_serials_json = None

            db.add(
                GoodsReceiptLine(
                    company_id=po.company_id,
                    goods_receipt_id=receipt.id,
                    purchase_order_id=po.id,
                    purchase_order_line_id=po_line.id,
                    product_id=po_line.product_id,
                    accepted_qty=accepted,
                    rejected_qty=rejected,
                    rejection_reason=rej_reason,
                    remarks=remarks,
                    ledger_entry_id=ledger_entry_id,
                    batch_number=tr_batch_num,
                    manufacturing_date=tr_mfg,
                    expiry_date=tr_exp,
                    serial_numbers_json=tr_serials_json,
                    bin_id=tr_bin_id,
                )
            )

            po_line.received_accepted_qty = (
                Decimal(po_line.received_accepted_qty) + accepted
            ).quantize(Q4, rounding=ROUND_HALF_UP)
            po_line.received_rejected_qty = (
                Decimal(po_line.received_rejected_qty) + rejected
            ).quantize(Q4, rounding=ROUND_HALF_UP)

        prev_status = po.status
        all_complete = all(
            (Decimal(ln.received_accepted_qty) + Decimal(ln.received_rejected_qty)) >= Decimal(ln.ordered_qty)
            for ln in po_lines
        )
        po.status = "FULLY_RECEIVED" if all_complete else "PARTIALLY_RECEIVED"
        po.updated_at = now

        _append_history(
            db,
            po=po,
            action="RECEIPT_POSTED",
            from_status=prev_status,
            to_status=po.status,
            actor_id=actor.id,
            remarks=f"Posted Goods Receipt {receipt_number}"
            + (" (with over-receive override)." if override_used else "."),
        )
        record_audit_event(
            db,
            action="goods_receipt.posted",
            entity_type="goods_receipt",
            entity_id=receipt.id,
            entity_label=receipt_number,
            actor=actor,
            company_id=po.company_id,
            warehouse_id=po.warehouse_id,
            changes={"before": {"po_status": prev_status}, "after": {"po_status": po.status}},
            metadata={
                "po_id": str(po.id),
                "po_number": po.po_number,
                "receipt_number": receipt_number,
                "over_receive_override": override_used,
            },
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise POConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        if idem_key is not None:
            replay = _find_goods_receipt_replay(
                db,
                company_id=po.company_id,
                po_number=po.po_number,
                idempotency_key=idem_key,
                fingerprint=fingerprint,
            )
            if replay is not None:
                return replay
        raise POConflictError("Could not post goods receipt due to a concurrent conflict.") from exc

    loaded_receipt = db.execute(
        select(GoodsReceipt)
        .where(GoodsReceipt.id == receipt.id)
        .options(
            joinedload(GoodsReceipt.warehouse),
            joinedload(GoodsReceipt.received_by),
            joinedload(GoodsReceipt.override_by),
            selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
        )
    ).unique().scalar_one()
    return _build_receipt_out(loaded_receipt, po_number=po.po_number, replayed=False)


def list_purchase_orders(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    search: str | None = None,
    status_filter: str | None = None,
    supplier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    po_date_from: date | None = None,
    po_date_to: date | None = None,
    expected_from: date | None = None,
    expected_to: date | None = None,
    has_outstanding: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedPOResponse[PurchaseOrderListItemOut]:
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id, allowed_warehouse_ids)

    stmt = select(PurchaseOrder)
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedPOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(allowed_warehouse_ids))
    if status_filter:
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if po_date_from is not None:
        stmt = stmt.where(PurchaseOrder.po_date >= po_date_from)
    if po_date_to is not None:
        stmt = stmt.where(PurchaseOrder.po_date <= po_date_to)
    if expected_from is not None:
        stmt = stmt.where(PurchaseOrder.expected_delivery_date >= expected_from)
    if expected_to is not None:
        stmt = stmt.where(PurchaseOrder.expected_delivery_date <= expected_to)
    if product_id is not None:
        stmt = stmt.where(
            PurchaseOrder.id.in_(
                select(PurchaseOrderLine.purchase_order_id).where(
                    PurchaseOrderLine.product_id == product_id
                )
            )
        )
    if has_outstanding is True:
        stmt = stmt.where(PurchaseOrder.status.in_(("APPROVED", "PARTIALLY_RECEIVED")))
    elif has_outstanding is False:
        stmt = stmt.where(PurchaseOrder.status.notin_(("APPROVED", "PARTIALLY_RECEIVED")))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.join(Supplier, Supplier.id == PurchaseOrder.supplier_id).where(
            or_(PurchaseOrder.po_number.ilike(pat), Supplier.name.ilike(pat), Supplier.code.ilike(pat))
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    sort_col_map = {
        "created_at": PurchaseOrder.created_at,
        "po_date": PurchaseOrder.po_date,
        "expected_delivery_date": PurchaseOrder.expected_delivery_date,
        "po_number": PurchaseOrder.po_number,
        "grand_total": PurchaseOrder.grand_total,
        "status": PurchaseOrder.status,
    }
    sort_col = sort_col_map.get(sort_by, PurchaseOrder.created_at)
    order_clause = sort_col.asc() if sort_dir.lower() == "asc" else sort_col.desc()

    items_stmt = (
        stmt.options(
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.warehouse),
            joinedload(PurchaseOrder.created_by),
            joinedload(PurchaseOrder.approved_by),
            selectinload(PurchaseOrder.lines),
        )
        .order_by(order_clause, PurchaseOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = list(db.execute(items_stmt).unique().scalars().all())
    return PaginatedPOResponse(
        items=[_build_po_list_item(po) for po in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_purchase_order_detail(
    db: Session,
    *,
    po_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> PurchaseOrderDetailOut:
    po = _load_scoped_po_for_read(
        db, po_id=po_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids
    )
    return _build_po_detail(po)


def list_po_lines(
    db: Session,
    *,
    po_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> list[PurchaseOrderLineOut]:
    detail = get_purchase_order_detail(
        db, po_id=po_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids
    )
    return detail.lines


def get_goods_receipt_detail(
    db: Session,
    *,
    receipt_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> GoodsReceiptOut:
    gr = db.execute(
        select(GoodsReceipt)
        .where(GoodsReceipt.id == receipt_id)
        .options(
            joinedload(GoodsReceipt.purchase_order),
            joinedload(GoodsReceipt.warehouse),
            joinedload(GoodsReceipt.received_by),
            joinedload(GoodsReceipt.override_by),
            selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
        )
    ).unique().scalar_one_or_none()
    if gr is None:
        raise PONotFoundError("Goods receipt not found.")
    if company_id is not None and gr.company_id != company_id:
        raise PONotFoundError("Goods receipt not found.")
    _validate_warehouse_scope(gr.warehouse_id, allowed_warehouse_ids)
    return _build_receipt_out(gr, po_number=gr.purchase_order.po_number)


def list_goods_receipts(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    po_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedPOResponse[GoodsReceiptOut]:
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id, allowed_warehouse_ids)

    stmt = select(GoodsReceipt).join(
        PurchaseOrder, PurchaseOrder.id == GoodsReceipt.purchase_order_id
    )
    if company_id is not None:
        stmt = stmt.where(GoodsReceipt.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(GoodsReceipt.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedPOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(GoodsReceipt.warehouse_id.in_(allowed_warehouse_ids))
    if po_id is not None:
        stmt = stmt.where(GoodsReceipt.purchase_order_id == po_id)
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if date_from is not None:
        stmt = stmt.where(
            GoodsReceipt.receipt_date >= datetime(date_from.year, date_from.month, date_from.day, tzinfo=timezone.utc)
        )
    if date_to is not None:
        stmt = stmt.where(
            GoodsReceipt.receipt_date
            <= datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59, 999999, tzinfo=timezone.utc)
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(GoodsReceipt.purchase_order),
                joinedload(GoodsReceipt.warehouse),
                joinedload(GoodsReceipt.received_by),
                joinedload(GoodsReceipt.override_by),
                selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
            )
            .order_by(GoodsReceipt.receipt_date.desc(), GoodsReceipt.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedPOResponse(
        items=[_build_receipt_out(gr, po_number=gr.purchase_order.po_number) for gr in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_purchase_history(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    supplier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PurchaseHistorySummaryOut:
    page_data = list_purchase_orders(
        db,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
        supplier_id=supplier_id,
        warehouse_id=warehouse_id,
        status_filter=status_filter,
        po_date_from=date_from,
        po_date_to=date_to,
        page=page,
        page_size=page_size,
    )
    total_amt_stmt = select(func.coalesce(func.sum(PurchaseOrder.grand_total), 0)).where(
        PurchaseOrder.status != "CANCELLED"
    )
    if company_id is not None:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.company_id == company_id)
    if warehouse_id is not None:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PurchaseHistorySummaryOut(
                po_count=0, total_amount="0.00", currency_code="INR", items=[], total=0, page=page, page_size=page_size
            )
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.warehouse_id.in_(allowed_warehouse_ids))
    if supplier_id is not None:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status_filter:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.status == status_filter)
    if date_from is not None:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.po_date >= date_from)
    if date_to is not None:
        total_amt_stmt = total_amt_stmt.where(PurchaseOrder.po_date <= date_to)

    total_amount = Decimal(str(db.scalar(total_amt_stmt) or 0)).quantize(Q2, rounding=ROUND_HALF_UP)
    currency = page_data.items[0].currency_code if page_data.items else "INR"
    return PurchaseHistorySummaryOut(
        po_count=page_data.total,
        total_amount=_fmt2(total_amount),
        currency_code=currency,
        items=page_data.items,
        total=page_data.total,
        page=page_data.page,
        page_size=page_data.page_size,
    )


def get_product_purchase_history(
    db: Session,
    *,
    product_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedPOResponse[ProductPriceHistoryItemOut]:
    stmt = (
        select(PurchaseOrderLine)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
        .where(PurchaseOrderLine.product_id == product_id)
    )
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedPOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(allowed_warehouse_ids))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(PurchaseOrderLine.purchase_order).joinedload(PurchaseOrder.supplier),
                joinedload(PurchaseOrderLine.purchase_order).joinedload(PurchaseOrder.warehouse),
            )
            .order_by(PurchaseOrder.po_date.desc(), PurchaseOrder.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedPOResponse(
        items=[
            ProductPriceHistoryItemOut(
                purchase_order_id=ln.purchase_order.id,
                po_number=ln.purchase_order.po_number,
                po_date=ln.purchase_order.po_date,
                status=ln.purchase_order.status,  # type: ignore[arg-type]
                supplier=_supplier_ref(ln.purchase_order.supplier),
                warehouse=_warehouse_ref(ln.purchase_order.warehouse),
                currency_code=ln.purchase_order.currency_code,
                ordered_qty=_fmt4(ln.ordered_qty),
                unit_price=_fmt6(ln.unit_price),
                line_total=_fmt2(ln.line_total),
                received_accepted_qty=_fmt4(ln.received_accepted_qty),
                received_rejected_qty=_fmt4(ln.received_rejected_qty),
            )
            for ln in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_incoming_reconciliation(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
) -> IncomingReconciliationResultOut:
    """Compare inventory_balances.incoming_qty against outstanding APPROVED/PARTIALLY_RECEIVED PO lines."""
    bal_stmt = select(InventoryBalance).options(
        joinedload(InventoryBalance.warehouse),
        joinedload(InventoryBalance.product),
    )
    if company_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.company_id == company_id)
    if warehouse_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id == warehouse_id)

    balances = {
        (b.company_id, b.warehouse_id, b.product_id): b
        for b in db.scalars(bal_stmt).all()
    }

    po_stmt = (
        select(PurchaseOrderLine, PurchaseOrder.warehouse_id)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
        .where(PurchaseOrder.status.in_(("APPROVED", "PARTIALLY_RECEIVED")))
    )
    if company_id is not None:
        po_stmt = po_stmt.where(PurchaseOrder.company_id == company_id)
    if warehouse_id is not None:
        po_stmt = po_stmt.where(PurchaseOrder.warehouse_id == warehouse_id)

    po_outstanding: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], Decimal] = {}
    for ln, wh_id in db.execute(po_stmt).all():
        key = (ln.company_id, wh_id, ln.product_id)
        rem = _line_remaining_qty(ln)
        if rem > ZERO4:
            po_outstanding[key] = (po_outstanding.get(key, ZERO4) + rem).quantize(Q4, rounding=ROUND_HALF_UP)

    all_keys = sorted(set(balances.keys()) | set(po_outstanding.keys()), key=lambda k: (str(k[0]), str(k[1]), str(k[2])))
    items: list[IncomingReconciliationItemOut] = []
    mismatched = 0

    for key in all_keys:
        cid, wh_id, pid = key
        bal = balances.get(key)
        bal_inc = Decimal(bal.incoming_qty).quantize(Q4) if bal else ZERO4
        po_inc = po_outstanding.get(key, ZERO4)
        diff = (bal_inc - po_inc).quantize(Q4)
        is_ok = diff == ZERO4
        if not is_ok:
            mismatched += 1
        wh_code = bal.warehouse.code if bal else (db.scalar(select(Warehouse.code).where(Warehouse.id == wh_id)) or "")
        sku = bal.product.sku if bal else (db.scalar(select(Product.sku).where(Product.id == pid)) or "")
        items.append(
            IncomingReconciliationItemOut(
                company_id=cid,
                warehouse_id=wh_id,
                product_id=pid,
                warehouse_code=wh_code,
                product_sku=sku,
                balance_incoming_qty=_fmt4(bal_inc),
                po_outstanding_qty=_fmt4(po_inc),
                difference=_fmt4(diff),
                is_reconciled=is_ok,
            )
        )

    return IncomingReconciliationResultOut(
        checked_pairs=len(items),
        mismatched_count=mismatched,
        items=items,
    )
