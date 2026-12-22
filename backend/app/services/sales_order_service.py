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
    Customer,
    GoodsIssue,
    GoodsIssueLine,
    InventoryBalance,
    Product,
    SO_ADMIN_ROLES,
    SalesOrder,
    SalesOrderHistory,
    SalesOrderLine,
    SalesOrderSequence,
    StockLedgerEntry,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.sales_orders import (
    GoodsIssueCreateIn,
    GoodsIssueLineOut,
    GoodsIssueOut,
    PaginatedSOResponse,
    ProductSalesHistoryItemOut,
    ReservationReconciliationItemOut,
    ReservationReconciliationResultOut,
    SalesHistorySummaryOut,
    SalesOrderCreateIn,
    SalesOrderDetailOut,
    SalesOrderHistoryOut,
    SalesOrderLineIn,
    SalesOrderLineOut,
    SalesOrderListItemOut,
    SalesOrderUpdateIn,
    SOApproveIn,
    SORefCustomerOut,
    SORefProductOut,
    SORefUserOut,
    SORefWarehouseOut,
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
from app.services.purchase_order_service import _calculate_line_amounts

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")
ZERO2 = Decimal("0.00")
ZERO4 = Decimal("0.0000")


class SOError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class SONotFoundError(SOError):
    def __init__(self, message: str = "Sales order not found.") -> None:
        super().__init__(message, status_code=404)


class SOConflictError(SOError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


class SOValidationError(SOError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class SOForbiddenError(SOError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


def _fmt2(v: Decimal | None) -> str:
    return f"{Decimal(v if v is not None else ZERO2).quantize(Q2, rounding=ROUND_HALF_UP):.2f}"


def _fmt4(v: Decimal | None) -> str:
    return f"{Decimal(v if v is not None else ZERO4).quantize(Q4, rounding=ROUND_HALF_UP):.4f}"


def _fmt6(v: Decimal | None) -> str:
    return f"{Decimal(v if v is not None else Decimal('0')).quantize(Q6, rounding=ROUND_HALF_UP):.6f}"


def _user_ref(u: User | None) -> SORefUserOut | None:
    if u is None:
        return None
    return SORefUserOut(id=u.id, full_name=u.full_name, email=u.email)


def _customer_ref(c: Customer) -> SORefCustomerOut:
    return SORefCustomerOut(id=c.id, code=c.code, name=c.name, email=c.email, phone=c.phone)


def _warehouse_ref(w: Warehouse) -> SORefWarehouseOut:
    return SORefWarehouseOut(id=w.id, code=w.code, name=w.name)


def _product_ref(p: Product) -> SORefProductOut:
    return SORefProductOut(id=p.id, sku=p.sku, name=p.name, unit_of_measure=p.unit_of_measure)


def _validate_wh_scope(warehouse_id: uuid.UUID, allowed_warehouse_ids: list[uuid.UUID] | None) -> None:
    if allowed_warehouse_ids is not None and warehouse_id not in set(allowed_warehouse_ids):
        raise SONotFoundError("Sales order or warehouse not found.")


def _next_so_seq_number(db: Session, company_id: uuid.UUID, *, kind: str) -> str:
    now = _utc_now()
    vals = {"company_id": company_id, "so_next_number": 1, "gi_next_number": 1, "updated_at": now}
    if _is_postgres(db):
        stmt = pg_insert(SalesOrderSequence).values(**vals).on_conflict_do_nothing(index_elements=["company_id"])
    else:
        stmt = sqlite_insert(SalesOrderSequence).values(**vals).on_conflict_do_nothing(index_elements=["company_id"])
    db.execute(stmt)
    db.flush()

    lock_stmt = (
        select(SalesOrderSequence)
        .where(SalesOrderSequence.company_id == company_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lock_stmt = lock_stmt.with_for_update()
    seq = db.execute(lock_stmt).scalar_one()

    if kind == "SO":
        defaults = get_effective_company_defaults(db, company_id)
        num = seq.so_next_number
        seq.so_next_number = num + 1
        seq.updated_at = now
        db.flush()
        return f"{defaults.sales_order_prefix}-{num:06d}"
    num = seq.gi_next_number
    seq.gi_next_number = num + 1
    seq.updated_at = now
    db.flush()
    return f"GI-{num:06d}"


def _line_remaining_qty(ln: SalesOrderLine) -> Decimal:
    return max(ZERO4, Decimal(ln.ordered_qty) - Decimal(ln.fulfilled_qty)).quantize(Q4, rounding=ROUND_HALF_UP)


def _append_history(
    db: Session,
    *,
    so: SalesOrder,
    action: str,
    from_status: str | None,
    to_status: str,
    actor_id: uuid.UUID,
    remarks: str | None = None,
) -> None:
    db.add(
        SalesOrderHistory(
            company_id=so.company_id,
            sales_order_id=so.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            remarks=remarks.strip() if remarks else None,
            created_at=_utc_now(),
        )
    )


def _validate_so_header_entities(
    db: Session,
    *,
    company_id: uuid.UUID,
    customer_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    order_date: date,
    requested_delivery_date: date | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> tuple[Company, Customer, Warehouse]:
    company = db.scalar(select(Company).where(Company.id == company_id))
    if company is None:
        raise SONotFoundError("Company not found.")
    if not company.is_active:
        raise SOValidationError("Cannot perform sales order operations for a deactivated company.")

    _validate_wh_scope(warehouse_id, allowed_warehouse_ids)

    warehouse = db.scalar(
        select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.company_id == company_id)
    )
    if warehouse is None:
        raise SONotFoundError("Warehouse not found.")
    if not warehouse.is_active:
        raise SOValidationError(f"Warehouse '{warehouse.code}' is inactive.")

    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.company_id == company_id)
    )
    if customer is None:
        raise SONotFoundError("Customer not found.")
    if not customer.is_active:
        raise SOValidationError(f"Customer '{customer.code}' is inactive.")

    if requested_delivery_date is not None and requested_delivery_date < order_date:
        raise SOValidationError("Requested delivery date cannot be earlier than order date.")

    return company, customer, warehouse


def _validate_and_prepare_lines(
    db: Session,
    *,
    company_id: uuid.UUID,
    line_inputs: list[SalesOrderLineIn],
) -> tuple[list[dict], Decimal, Decimal, Decimal, Decimal]:
    product_ids = [ln.product_id for ln in line_inputs]
    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(Product.company_id == company_id, Product.id.in_(product_ids))
        ).all()
    }

    prepared: list[dict] = []
    header_sub = ZERO2
    header_disc = ZERO2
    header_tax = ZERO2
    header_grand = ZERO2

    for idx, ln in enumerate(line_inputs, start=1):
        product = products.get(ln.product_id)
        if product is None:
            raise SONotFoundError(f"Product {ln.product_id} was not found in this company.")
        if not product.is_active:
            raise SOValidationError(f"Product '{product.sku}' is inactive and cannot be ordered.")

        ordered_qty = Decimal(ln.ordered_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        unit_price = Decimal(ln.unit_price).quantize(Q6, rounding=ROUND_HALF_UP)
        disc_val = Decimal(ln.discount_value).quantize(Q4, rounding=ROUND_HALF_UP)
        tax_pct = Decimal(ln.tax_percent).quantize(Q4, rounding=ROUND_HALF_UP)

        try:
            _validate_discrete_quantity(ordered_qty, product.unit_of_measure)
            disc_amt, sub_amt, tax_amt, total_amt = _calculate_line_amounts(
                ordered_qty=ordered_qty,
                unit_price=unit_price,
                discount_type=ln.discount_type,
                discount_value=disc_val,
                tax_percent=tax_pct,
            )
        except Exception as exc:
            raise SOValidationError(str(exc)) from exc

        header_disc += disc_amt
        header_sub += sub_amt
        header_tax += tax_amt
        header_grand += total_amt

        prepared.append(
            {
                "line_number": idx,
                "product_id": product.id,
                "uom": product.unit_of_measure,
                "ordered_qty": ordered_qty,
                "reserved_qty": ZERO4,
                "fulfilled_qty": ZERO4,
                "unit_price": unit_price,
                "discount_type": ln.discount_type,
                "discount_value": disc_val if ln.discount_type != "NONE" else ZERO4,
                "discount_amount": disc_amt,
                "tax_percent": tax_pct,
                "line_subtotal": sub_amt,
                "tax_amount": tax_amt,
                "line_total": total_amt,
                "notes": ln.notes.strip() if ln.notes else None,
            }
        )

    return (
        prepared,
        header_sub.quantize(Q2, rounding=ROUND_HALF_UP),
        header_disc.quantize(Q2, rounding=ROUND_HALF_UP),
        header_tax.quantize(Q2, rounding=ROUND_HALF_UP),
        header_grand.quantize(Q2, rounding=ROUND_HALF_UP),
    )


def _build_gi_out(gi: GoodsIssue, *, so_number: str, replayed: bool = False) -> GoodsIssueOut:
    return GoodsIssueOut(
        id=gi.id,
        company_id=gi.company_id,
        sales_order_id=gi.sales_order_id,
        so_number=so_number,
        warehouse=_warehouse_ref(gi.warehouse),
        issue_number=gi.issue_number,
        issue_date=_ensure_utc(gi.issue_date),
        status=gi.status,  # type: ignore[arg-type]
        notes=gi.notes,
        issued_by=_user_ref(gi.issued_by),  # type: ignore[arg-type]
        posted_at=_ensure_utc(gi.posted_at),
        created_at=_ensure_utc(gi.created_at),
        replayed=replayed,
        lines=[
            GoodsIssueLineOut(
                id=ln.id,
                sales_order_line_id=ln.sales_order_line_id,
                product=_product_ref(ln.product),
                issued_qty=_fmt4(ln.issued_qty),
                remarks=ln.remarks,
                ledger_entry_id=ln.ledger_entry_id,
            )
            for ln in gi.lines
        ],
    )


def _build_so_list_item(so: SalesOrder) -> SalesOrderListItemOut:
    tot_ord = ZERO4
    tot_res = ZERO4
    tot_ful = ZERO4
    tot_out = ZERO4
    for ln in so.lines:
        oq = Decimal(ln.ordered_qty)
        fq = Decimal(ln.fulfilled_qty)
        tot_ord += oq
        tot_res += Decimal(ln.reserved_qty)
        tot_ful += fq
        if so.status in ("DRAFT", "SUBMITTED", "APPROVED", "PARTIALLY_FULFILLED"):
            tot_out += max(ZERO4, oq - fq)

    return SalesOrderListItemOut(
        id=so.id,
        company_id=so.company_id,
        so_number=so.so_number,
        customer=_customer_ref(so.customer),
        warehouse=_warehouse_ref(so.warehouse),
        order_date=so.order_date,
        requested_delivery_date=so.requested_delivery_date,
        currency_code=so.currency_code,
        customer_reference=so.customer_reference,
        status=so.status,  # type: ignore[arg-type]
        subtotal_amount=_fmt2(so.subtotal_amount),
        discount_amount=_fmt2(so.discount_amount),
        tax_amount=_fmt2(so.tax_amount),
        grand_total=_fmt2(so.grand_total),
        total_ordered_qty=_fmt4(tot_ord),
        total_reserved_qty=_fmt4(tot_res),
        total_fulfilled_qty=_fmt4(tot_ful),
        total_outstanding_qty=_fmt4(tot_out),
        line_count=len(so.lines),
        created_by=_user_ref(so.created_by),  # type: ignore[arg-type]
        approved_by=_user_ref(so.approved_by),
        approved_at=_ensure_utc(so.approved_at) if so.approved_at else None,
        created_at=_ensure_utc(so.created_at),
        updated_at=_ensure_utc(so.updated_at),
    )


def _build_so_detail(so: SalesOrder, *, replayed: bool = False) -> SalesOrderDetailOut:
    base = _build_so_list_item(so)
    return SalesOrderDetailOut(
        **base.model_dump(),
        notes=so.notes,
        delivery_instructions=so.delivery_instructions,
        cancel_reason=so.cancel_reason,
        submitted_by=_user_ref(so.submitted_by),
        submitted_at=_ensure_utc(so.submitted_at) if so.submitted_at else None,
        cancelled_by=_user_ref(so.cancelled_by),
        cancelled_at=_ensure_utc(so.cancelled_at) if so.cancelled_at else None,
        insufficient_stock_override=so.insufficient_stock_override,
        override_reason=so.override_reason,
        override_by=_user_ref(so.override_by),
        override_at=_ensure_utc(so.override_at) if so.override_at else None,
        replayed=replayed,
        lines=[
            SalesOrderLineOut(
                id=ln.id,
                line_number=ln.line_number,
                product=_product_ref(ln.product),
                uom=ln.uom,
                ordered_qty=_fmt4(ln.ordered_qty),
                reserved_qty=_fmt4(ln.reserved_qty),
                fulfilled_qty=_fmt4(ln.fulfilled_qty),
                remaining_qty=_fmt4(_line_remaining_qty(ln)),
                unit_price=_fmt6(ln.unit_price),
                discount_type=ln.discount_type,  # type: ignore[arg-type]
                discount_value=_fmt4(ln.discount_value),
                discount_amount=_fmt2(ln.discount_amount),
                tax_percent=_fmt4(ln.tax_percent),
                line_subtotal=_fmt2(ln.line_subtotal),
                tax_amount=_fmt2(ln.tax_amount),
                line_total=_fmt2(ln.line_total),
                notes=ln.notes,
            )
            for ln in so.lines
        ],
        history=[
            SalesOrderHistoryOut(
                id=h.id,
                action=h.action,
                from_status=h.from_status,
                to_status=h.to_status,
                actor=_user_ref(h.actor),  # type: ignore[arg-type]
                remarks=h.remarks,
                created_at=_ensure_utc(h.created_at),
            )
            for h in so.history
        ],
        goods_issues=[_build_gi_out(gi, so_number=so.so_number) for gi in so.goods_issues],
    )


def _so_detail_query(so_id: uuid.UUID):
    return (
        select(SalesOrder)
        .where(SalesOrder.id == so_id)
        .options(
            joinedload(SalesOrder.customer),
            joinedload(SalesOrder.warehouse),
            joinedload(SalesOrder.created_by),
            joinedload(SalesOrder.submitted_by),
            joinedload(SalesOrder.approved_by),
            joinedload(SalesOrder.cancelled_by),
            joinedload(SalesOrder.override_by),
            selectinload(SalesOrder.lines).joinedload(SalesOrderLine.product),
            selectinload(SalesOrder.history).joinedload(SalesOrderHistory.actor),
            selectinload(SalesOrder.goods_issues).options(
                joinedload(GoodsIssue.warehouse),
                joinedload(GoodsIssue.issued_by),
                selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
            ),
        )
    )


def _lock_so_row(
    db: Session,
    *,
    so_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> SalesOrder:
    stmt = (
        select(SalesOrder)
        .where(SalesOrder.id == so_id)
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    so = db.execute(stmt).scalar_one_or_none()
    if so is None:
        raise SONotFoundError("Sales order not found.")
    if company_id is not None and so.company_id != company_id:
        raise SONotFoundError("Sales order not found.")
    _validate_wh_scope(so.warehouse_id, allowed_warehouse_ids)
    return so


def create_sales_order(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: SalesOrderCreateIn,
    actor: User,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> SalesOrderDetailOut:
    _validate_so_header_entities(
        db,
        company_id=company_id,
        customer_id=payload.customer_id,
        warehouse_id=payload.warehouse_id,
        order_date=payload.order_date,
        requested_delivery_date=payload.requested_delivery_date,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    prepared_lines, subtotal, discount, tax, grand = _validate_and_prepare_lines(
        db, company_id=company_id, line_inputs=payload.lines
    )

    try:
        so_number = _next_so_seq_number(db, company_id, kind="SO")
        now = _utc_now()
        so = SalesOrder(
            company_id=company_id,
            customer_id=payload.customer_id,
            warehouse_id=payload.warehouse_id,
            so_number=so_number,
            order_date=payload.order_date,
            requested_delivery_date=payload.requested_delivery_date,
            currency_code=(
                payload.currency_code
                or get_effective_company_defaults(db, company_id).base_currency
            ),
            customer_reference=payload.customer_reference.strip() if payload.customer_reference else None,
            status="DRAFT",
            notes=payload.notes.strip() if payload.notes else None,
            delivery_instructions=payload.delivery_instructions.strip() if payload.delivery_instructions else None,
            subtotal_amount=subtotal,
            discount_amount=discount,
            tax_amount=tax,
            grand_total=grand,
            created_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(so)
        db.flush()
        for ln in prepared_lines:
            db.add(SalesOrderLine(company_id=company_id, sales_order_id=so.id, **ln))
        _append_history(
            db,
            so=so,
            action="CREATED",
            from_status=None,
            to_status="DRAFT",
            actor_id=actor.id,
            remarks=f"Created draft Sales Order {so_number}.",
        )
        record_audit_event(
            db,
            action="sales_order.created",
            entity_type="sales_order",
            entity_id=so.id,
            entity_label=so.so_number,
            actor=actor,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            changes={"after": {"status": so.status, "grand_total": str(so.grand_total)}},
            metadata={"so_number": so.so_number, "line_count": len(prepared_lines)},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise SOConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise SOConflictError("Could not create sales order due to a constraint conflict.") from exc

    return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one())


def update_draft_sales_order(
    db: Session,
    *,
    so_id: uuid.UUID,
    payload: SalesOrderUpdateIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> SalesOrderDetailOut:
    so = _lock_so_row(db, so_id=so_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if so.status != "DRAFT":
        raise SOConflictError("Only Draft sales orders can be edited.")
    if actor.role == UserRole.WAREHOUSE_MANAGER.value and so.created_by_id != actor.id:
        raise SOForbiddenError("Warehouse Managers can only edit draft sales orders they created.")

    new_customer_id = payload.customer_id if payload.customer_id is not None else so.customer_id
    new_warehouse_id = payload.warehouse_id if payload.warehouse_id is not None else so.warehouse_id
    new_order_date = payload.order_date if payload.order_date is not None else so.order_date
    new_req_date = (
        payload.requested_delivery_date
        if "requested_delivery_date" in payload.model_fields_set
        else so.requested_delivery_date
    )

    _validate_so_header_entities(
        db,
        company_id=so.company_id,
        customer_id=new_customer_id,
        warehouse_id=new_warehouse_id,
        order_date=new_order_date,
        requested_delivery_date=new_req_date,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    try:
        so.customer_id = new_customer_id
        so.warehouse_id = new_warehouse_id
        so.order_date = new_order_date
        so.requested_delivery_date = new_req_date
        if payload.currency_code is not None:
            so.currency_code = payload.currency_code
        for field in ("customer_reference", "notes", "delivery_instructions"):
            if field in payload.model_fields_set:
                val = getattr(payload, field)
                setattr(so, field, val.strip() if isinstance(val, str) and val.strip() else None)

        if payload.lines is not None:
            prepared_lines, subtotal, discount, tax, grand = _validate_and_prepare_lines(
                db, company_id=so.company_id, line_inputs=payload.lines
            )
            for old_ln in list(
                db.scalars(select(SalesOrderLine).where(SalesOrderLine.sales_order_id == so.id)).all()
            ):
                db.delete(old_ln)
            db.flush()
            for ln in prepared_lines:
                db.add(SalesOrderLine(company_id=so.company_id, sales_order_id=so.id, **ln))
            so.subtotal_amount = subtotal
            so.discount_amount = discount
            so.tax_amount = tax
            so.grand_total = grand

        so.updated_at = _utc_now()
        _append_history(
            db,
            so=so,
            action="UPDATED",
            from_status="DRAFT",
            to_status="DRAFT",
            actor_id=actor.id,
            remarks="Updated draft sales order.",
        )
        record_audit_event(
            db,
            action="sales_order.updated",
            entity_type="sales_order",
            entity_id=so.id,
            entity_label=so.so_number,
            actor=actor,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            changes={"after": {"status": so.status, "grand_total": str(so.grand_total)}},
            metadata={"so_number": so.so_number},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise SOConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise SOConflictError("Could not update sales order due to a constraint conflict.") from exc

    return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one())


def submit_sales_order(
    db: Session,
    *,
    so_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    remarks: str | None = None,
) -> SalesOrderDetailOut:
    so = _lock_so_row(db, so_id=so_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)
    if so.status != "DRAFT":
        raise SOConflictError(f"Cannot submit a sales order in '{so.status}' status.")

    line_count = db.scalar(select(func.count(SalesOrderLine.id)).where(SalesOrderLine.sales_order_id == so.id)) or 0
    if line_count == 0:
        raise SOValidationError("Sales order must have at least one line before submitting.")

    now = _utc_now()
    so.status = "SUBMITTED"
    so.submitted_by_id = actor.id
    so.submitted_at = now
    so.updated_at = now
    _append_history(
        db,
        so=so,
        action="SUBMITTED",
        from_status="DRAFT",
        to_status="SUBMITTED",
        actor_id=actor.id,
        remarks=remarks or "Submitted for approval.",
    )
    record_audit_event(
        db,
        action="sales_order.submitted",
        entity_type="sales_order",
        entity_id=so.id,
        entity_label=so.so_number,
        actor=actor,
        company_id=so.company_id,
        warehouse_id=so.warehouse_id,
        changes={"before": {"status": "DRAFT"}, "after": {"status": "SUBMITTED"}},
        metadata={"so_number": so.so_number, "remarks": remarks},
        commit=False,
    )
    db.commit()
    return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one())


def approve_sales_order(
    db: Session,
    *,
    so_id: uuid.UUID,
    payload: SOApproveIn,
    actor: User,
    company_id: uuid.UUID | None,
    header_idempotency_key: str | None = None,
) -> SalesOrderDetailOut:
    if actor.role not in SO_ADMIN_ROLES:
        raise SOForbiddenError("Only Super Admin or Company Admin can approve sales orders.")

    so = _lock_so_row(db, so_id=so_id, company_id=company_id, allowed_warehouse_ids=None)

    idem_key = _normalize_idempotency_key(header_idempotency_key or payload.idempotency_key)
    fingerprint = _compute_fingerprint(
        {
            "so_id": str(so.id),
            "override": payload.insufficient_stock_override,
            "reason": (payload.override_reason or "").strip(),
        }
    )

    if idem_key is not None and so.approval_idempotency_key == idem_key:
        if so.approval_fingerprint != fingerprint:
            raise SOConflictError("Idempotency-Key was already used with a different approval payload.")
        return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one(), replayed=True)

    if so.status != "SUBMITTED":
        raise SOConflictError(f"Only Submitted sales orders can be approved (current: '{so.status}').")

    # Lock SO lines WITHOUT outer join so PostgreSQL FOR UPDATE succeeds.
    lines_stmt = (
        select(SalesOrderLine)
        .where(SalesOrderLine.sales_order_id == so.id)
        .order_by(SalesOrderLine.product_id.asc(), SalesOrderLine.id.asc())
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lines_stmt = lines_stmt.with_for_update()
    lines = list(db.scalars(lines_stmt).all())
    if not lines:
        raise SOValidationError("Cannot approve a sales order without lines.")

    product_ids = sorted({ln.product_id for ln in lines}, key=str)
    products = {
        p.id: p
        for p in db.scalars(select(Product).where(Product.id.in_(product_ids))).all()
    }

    # Lock inventory balances in deterministic (warehouse_id, product_id) order.
    locked_balances: dict[uuid.UUID, InventoryBalance] = {
        pid: _lock_balance_row(db, company_id=so.company_id, warehouse_id=so.warehouse_id, product_id=pid)
        for pid in product_ids
    }

    needed_by_product: dict[uuid.UUID, Decimal] = {}
    for ln in lines:
        needed_by_product[ln.product_id] = (
            needed_by_product.get(ln.product_id, ZERO4) + Decimal(ln.ordered_qty)
        ).quantize(Q4, rounding=ROUND_HALF_UP)

    shortages: list[str] = []
    available_remaining: dict[uuid.UUID, Decimal] = {}
    for pid in product_ids:
        bal = locked_balances[pid]
        # available = on_hand - reserved (incoming MUST NOT be counted!)
        avail = max(ZERO4, Decimal(bal.on_hand_qty) - Decimal(bal.reserved_qty)).quantize(Q4, rounding=ROUND_HALF_UP)
        available_remaining[pid] = avail
        needed = needed_by_product[pid]
        if avail < needed:
            sku = products[pid].sku if pid in products else str(pid)
            shortages.append(f"{sku} (need {needed:.4f}, available {avail:.4f})")

    override_used = False
    if shortages:
        if not payload.insufficient_stock_override:
            raise SOConflictError("Insufficient available stock for: " + ", ".join(shortages))
        if not (payload.override_reason and payload.override_reason.strip()):
            raise SOValidationError("A mandatory override_reason is required when overriding insufficient stock.")
        override_used = True

    try:
        now = _utc_now()
        # Reserve up to available stock per line so reserved_qty never exceeds on_hand_qty.
        for ln in lines:
            avail = available_remaining[ln.product_id]
            reserve_amt = min(Decimal(ln.ordered_qty), avail).quantize(Q4, rounding=ROUND_HALF_UP)
            ln.reserved_qty = reserve_amt
            available_remaining[ln.product_id] = (avail - reserve_amt).quantize(Q4, rounding=ROUND_HALF_UP)

            bal = locked_balances[ln.product_id]
            bal.reserved_qty = (Decimal(bal.reserved_qty) + reserve_amt).quantize(Q4, rounding=ROUND_HALF_UP)
            bal.updated_at = now

        so.status = "APPROVED"
        so.approved_by_id = actor.id
        so.approved_at = now
        so.updated_at = now
        so.insufficient_stock_override = override_used
        if override_used:
            so.override_reason = payload.override_reason.strip() if payload.override_reason else None
            so.override_by_id = actor.id
            so.override_at = now
        if idem_key is not None:
            so.approval_idempotency_key = idem_key
            so.approval_fingerprint = fingerprint

        _append_history(
            db,
            so=so,
            action="APPROVED",
            from_status="SUBMITTED",
            to_status="APPROVED",
            actor_id=actor.id,
            remarks=(payload.remarks or "Approved sales order and reserved available stock.")
            + (f" [Override: {payload.override_reason.strip()}]" if override_used and payload.override_reason else ""),
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            event_type="SO_STATUS",
            severity="INFO",
            title=f"Sales Order approved: {so.so_number}",
            message=f"Sales Order {so.so_number} is approved and stock has been reserved.",
            entity_type="sales_order",
            entity_id=so.id,
            dedupe_key=f"so_approved:{so.id}",
        )
        record_audit_event(
            db,
            action="sales_order.approved",
            entity_type="sales_order",
            entity_id=so.id,
            entity_label=so.so_number,
            actor=actor,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            changes={"before": {"status": "SUBMITTED"}, "after": {"status": "APPROVED"}},
            metadata={"so_number": so.so_number, "override_used": override_used},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise SOConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise SOConflictError("Could not approve sales order due to a concurrent conflict.") from exc

    return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one())


def cancel_sales_order(
    db: Session,
    *,
    so_id: uuid.UUID,
    actor: User,
    company_id: uuid.UUID | None,
    reason: str,
) -> SalesOrderDetailOut:
    if actor.role not in SO_ADMIN_ROLES:
        raise SOForbiddenError("Only Super Admin or Company Admin can cancel sales orders.")

    so = _lock_so_row(db, so_id=so_id, company_id=company_id, allowed_warehouse_ids=None)
    if so.status == "FULLY_FULFILLED":
        raise SOConflictError("Fully fulfilled sales orders cannot be cancelled.")
    if so.status == "CANCELLED":
        raise SOConflictError("Sales order is already cancelled.")

    prev_status = so.status
    now = _utc_now()

    try:
        if prev_status in ("APPROVED", "PARTIALLY_FULFILLED"):
            lines_stmt = (
                select(SalesOrderLine)
                .where(SalesOrderLine.sales_order_id == so.id)
                .order_by(SalesOrderLine.product_id.asc(), SalesOrderLine.id.asc())
                .execution_options(populate_existing=True)
            )
            if _is_postgres(db):
                lines_stmt = lines_stmt.with_for_update()
            lines = list(db.scalars(lines_stmt).all())

            release_by_product: dict[uuid.UUID, Decimal] = {}
            for ln in lines:
                res_q = Decimal(ln.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
                if res_q > ZERO4:
                    release_by_product[ln.product_id] = (
                        release_by_product.get(ln.product_id, ZERO4) + res_q
                    ).quantize(Q4, rounding=ROUND_HALF_UP)
                    ln.reserved_qty = ZERO4

            for pid in sorted(release_by_product.keys(), key=str):
                bal = _lock_balance_row(db, company_id=so.company_id, warehouse_id=so.warehouse_id, product_id=pid)
                bal.reserved_qty = max(ZERO4, Decimal(bal.reserved_qty) - release_by_product[pid]).quantize(
                    Q4, rounding=ROUND_HALF_UP
                )
                bal.updated_at = now

        so.status = "CANCELLED"
        so.cancel_reason = reason.strip()
        so.cancelled_by_id = actor.id
        so.cancelled_at = now
        so.updated_at = now
        _append_history(
            db,
            so=so,
            action="CANCELLED",
            from_status=prev_status,
            to_status="CANCELLED",
            actor_id=actor.id,
            remarks=reason.strip(),
        )
        record_audit_event(
            db,
            action="sales_order.cancelled",
            entity_type="sales_order",
            entity_id=so.id,
            entity_label=so.so_number,
            actor=actor,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            changes={"before": {"status": prev_status}, "after": {"status": "CANCELLED"}},
            metadata={"so_number": so.so_number, "reason": reason.strip()},
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise SOConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        raise SOConflictError("Could not cancel sales order due to a concurrent conflict.") from exc

    return _build_so_detail(db.execute(_so_detail_query(so.id)).unique().scalar_one())


def _find_goods_issue_replay(
    db: Session,
    *,
    company_id: uuid.UUID,
    so_number: str,
    idempotency_key: str,
    fingerprint: str,
) -> GoodsIssueOut | None:
    existing = db.execute(
        select(GoodsIssue)
        .where(GoodsIssue.company_id == company_id, GoodsIssue.idempotency_key == idempotency_key)
        .options(
            joinedload(GoodsIssue.warehouse),
            joinedload(GoodsIssue.issued_by),
            selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
        )
    ).unique().scalar_one_or_none()
    if existing is None:
        return None
    if existing.request_fingerprint != fingerprint:
        raise SOConflictError("Idempotency-Key was already used with a different goods issue payload.")
    return _build_gi_out(existing, so_number=so_number, replayed=True)


def post_goods_issue(
    db: Session,
    *,
    so_id: uuid.UUID,
    payload: GoodsIssueCreateIn,
    actor: User,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    header_idempotency_key: str | None = None,
) -> GoodsIssueOut:
    so = _lock_so_row(db, so_id=so_id, company_id=company_id, allowed_warehouse_ids=allowed_warehouse_ids)

    idem_key = _normalize_idempotency_key(header_idempotency_key or payload.idempotency_key)
    issue_date = _ensure_utc(payload.issue_date) if payload.issue_date else _utc_now()
    fingerprint = _compute_fingerprint(
        {
            "so_id": str(so.id),
            "lines": sorted(
                [
                    {"line_id": str(ln.sales_order_line_id), "issued_qty": _fmt4(Decimal(ln.issued_qty))}
                    for ln in payload.lines
                ],
                key=lambda x: x["line_id"],
            ),
        }
    )

    if idem_key is not None:
        replay = _find_goods_issue_replay(
            db, company_id=so.company_id, so_number=so.so_number, idempotency_key=idem_key, fingerprint=fingerprint
        )
        if replay is not None:
            return replay

    if so.status not in ("APPROVED", "PARTIALLY_FULFILLED"):
        raise SOConflictError(
            f"Goods can only be issued for Approved or Partially Fulfilled orders (current: '{so.status}')."
        )

    # Lock SO lines WITHOUT outer join so PostgreSQL FOR UPDATE succeeds.
    lines_stmt = (
        select(SalesOrderLine)
        .where(SalesOrderLine.sales_order_id == so.id)
        .order_by(SalesOrderLine.product_id.asc(), SalesOrderLine.id.asc())
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        lines_stmt = lines_stmt.with_for_update()
    so_lines = list(db.scalars(lines_stmt).all())
    so_lines_by_id = {ln.id: ln for ln in so_lines}

    seen: set[uuid.UUID] = set()
    validated: list[tuple[SalesOrderLine, Decimal, str | None]] = []
    tracking_by_so_line: dict[uuid.UUID, GoodsIssueLineIn] = {}

    for req_ln in payload.lines:
        if req_ln.sales_order_line_id in seen:
            raise SOValidationError("Duplicate sales_order_line_id in goods issue payload.")
        seen.add(req_ln.sales_order_line_id)

        so_line = so_lines_by_id.get(req_ln.sales_order_line_id)
        if so_line is None:
            raise SONotFoundError(f"Sales order line {req_ln.sales_order_line_id} does not belong to this order.")

        issued_qty = Decimal(req_ln.issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        if issued_qty <= ZERO4:
            raise SOValidationError(f"Line {so_line.line_number}: issued_qty must be greater than zero.")
        try:
            _validate_discrete_quantity(issued_qty, so_line.uom)
        except Exception as exc:
            raise SOValidationError(str(exc)) from exc

        remaining = _line_remaining_qty(so_line)
        if issued_qty > remaining:
            raise SOConflictError(
                f"Line {so_line.line_number}: issued quantity ({issued_qty:.4f}) exceeds remaining quantity ({remaining:.4f})."
            )
        line_reserved = Decimal(so_line.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        if issued_qty > line_reserved:
            raise SOConflictError(
                f"Line {so_line.line_number}: issued quantity ({issued_qty:.4f}) exceeds reserved stock ({line_reserved:.4f})."
            )

        validated.append((so_line, issued_qty, req_ln.remarks.strip() if req_ln.remarks else None))
        tracking_by_so_line[so_line.id] = req_ln

    try:
        now = _utc_now()
        issue_number = _next_so_seq_number(db, so.company_id, kind="GI")
        gi = GoodsIssue(
            company_id=so.company_id,
            sales_order_id=so.id,
            warehouse_id=so.warehouse_id,
            issue_number=issue_number,
            issue_date=issue_date,
            status="POSTED",
            notes=payload.notes.strip() if payload.notes else None,
            issued_by_id=actor.id,
            idempotency_key=idem_key,
            request_fingerprint=fingerprint if idem_key else None,
            posted_at=now,
            created_at=now,
        )
        db.add(gi)
        db.flush()

        # Lock inventory balances deterministically.
        unique_pids = sorted({v[0].product_id for v in validated}, key=str)
        locked_balances: dict[uuid.UUID, InventoryBalance] = {
            pid: _lock_balance_row(db, company_id=so.company_id, warehouse_id=so.warehouse_id, product_id=pid)
            for pid in unique_pids
        }

        for so_line, issued_qty, remarks in validated:
            bal = locked_balances[so_line.product_id]
            prev_on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            prev_reserved = Decimal(bal.reserved_qty).quantize(Q4, rounding=ROUND_HALF_UP)

            if prev_on_hand < issued_qty:
                raise SOConflictError(
                    f"Line {so_line.line_number}: insufficient on-hand stock ({prev_on_hand:.4f} < {issued_qty:.4f})."
                )
            if prev_reserved < issued_qty:
                raise SOConflictError(
                    f"Line {so_line.line_number}: insufficient reserved stock ({prev_reserved:.4f} < {issued_qty:.4f})."
                )

            new_on_hand = (prev_on_hand - issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            new_reserved = (prev_reserved - issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            bal.on_hand_qty = new_on_hand
            bal.reserved_qty = new_reserved
            bal.updated_at = now

            ledger = StockLedgerEntry(
                company_id=so.company_id,
                warehouse_id=so.warehouse_id,
                product_id=so_line.product_id,
                movement_type="SALES_ISSUE",
                quantity_delta=-issued_qty,
                previous_on_hand=prev_on_hand,
                new_on_hand=new_on_hand,
                previous_reserved=prev_reserved,
                new_reserved=new_reserved,
                reference_type="goods_issue",
                reference_id=gi.id,
                idempotency_key=f"gi:{gi.id}:{so_line.id}",
                reason_code="SALES_ISSUE",
                remarks=remarks or f"Issued against {so.so_number} ({issue_number})",
                transaction_date=issue_date,
                created_by_id=actor.id,
                created_at=now,
            )
            db.add(ledger)
            db.flush()
            from app.services.valuation_service import apply_outgoing_cost
            apply_outgoing_cost(
                db,
                company_id=so.company_id,
                warehouse_id=so.warehouse_id,
                product_id=so_line.product_id,
                new_qty=new_on_hand,
                issued_qty=issued_qty,
                movement_type="SALES_ISSUE",
                stock_ledger_entry_id=ledger.id,
                source_reference=issue_number,
                idempotency_key=f"val:gi:{gi.id}:{so_line.id}",
                actor=actor,
            )
            if new_on_hand <= ZERO4 or (bal.low_stock_threshold is not None and new_on_hand <= Decimal(bal.low_stock_threshold)):
                from app.services.notification_service import create_notification
                is_oos = new_on_hand <= ZERO4
                create_notification(
                    db,
                    company_id=so.company_id,
                    warehouse_id=so.warehouse_id,
                    event_type="OUT_OF_STOCK" if is_oos else "LOW_STOCK",
                    severity="CRITICAL" if is_oos else "WARNING",
                    title="Out of stock alert" if is_oos else "Low stock alert",
                    message=f"Stock balance dropped to {new_on_hand:.4f} after Goods Issue {issue_number}.",
                    entity_type="inventory_balance",
                    entity_id=bal.id,
                    dedupe_key=f"{'oos' if is_oos else 'low'}:{so.warehouse_id}:{so_line.product_id}:{gi.id}",
                )

            req_tr = tracking_by_so_line.get(so_line.id)
            tr_batch_num = req_tr.batch_number.strip().upper() if req_tr and req_tr.batch_number and req_tr.batch_number.strip() else None
            tr_serials = req_tr.serial_numbers if req_tr else None
            tr_bin_id = req_tr.bin_id if req_tr else None
            prod_obj = db.get(Product, so_line.product_id)
            tr_serials_json = None
            from app.services.tracking_integration_service import (
                deduct_batches_fefo,
                deduct_from_bin,
                dump_serials_json,
                issue_serials,
            )
            if tr_batch_num or (prod_obj is not None and (prod_obj.track_batches or prod_obj.track_expiry)):
                taken = deduct_batches_fefo(
                    db,
                    company_id=so.company_id,
                    warehouse_id=so.warehouse_id,
                    product_id=so_line.product_id,
                    qty=issued_qty,
                    explicit_batch_number=tr_batch_num,
                )
                if taken and not tr_batch_num:
                    tr_batch_num = taken[0][0].batch_number
            if tr_serials:
                issue_serials(
                    db,
                    company_id=so.company_id,
                    warehouse_id=so.warehouse_id,
                    product_id=so_line.product_id,
                    serial_numbers=tr_serials,
                )
                tr_serials_json = dump_serials_json(tr_serials)
            if tr_bin_id is not None:
                deduct_from_bin(
                    db,
                    company_id=so.company_id,
                    warehouse_id=so.warehouse_id,
                    bin_id=tr_bin_id,
                    product_id=so_line.product_id,
                    qty=issued_qty,
                )

            db.add(
                GoodsIssueLine(
                    company_id=so.company_id,
                    goods_issue_id=gi.id,
                    sales_order_id=so.id,
                    sales_order_line_id=so_line.id,
                    product_id=so_line.product_id,
                    issued_qty=issued_qty,
                    remarks=remarks,
                    ledger_entry_id=ledger.id,
                    batch_number=tr_batch_num,
                    serial_numbers_json=tr_serials_json,
                    bin_id=tr_bin_id,
                )
            )
            so_line.fulfilled_qty = (Decimal(so_line.fulfilled_qty) + issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            so_line.reserved_qty = (Decimal(so_line.reserved_qty) - issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)

        prev_status = so.status
        all_done = all(Decimal(ln.fulfilled_qty) >= Decimal(ln.ordered_qty) for ln in so_lines)
        so.status = "FULLY_FULFILLED" if all_done else "PARTIALLY_FULFILLED"
        so.updated_at = now
        _append_history(
            db,
            so=so,
            action="GOODS_ISSUED",
            from_status=prev_status,
            to_status=so.status,
            actor_id=actor.id,
            remarks=f"Posted Goods Issue {issue_number}.",
        )
        record_audit_event(
            db,
            action="goods_issue.posted",
            entity_type="goods_issue",
            entity_id=gi.id,
            entity_label=issue_number,
            actor=actor,
            company_id=so.company_id,
            warehouse_id=so.warehouse_id,
            changes={"before": {"so_status": prev_status}, "after": {"so_status": so.status}},
            metadata={
                "so_id": str(so.id),
                "so_number": so.so_number,
                "issue_number": issue_number,
            },
            commit=False,
        )
        db.commit()
    except Exception as exc:
        from app.services.tracking_integration_service import TrackingIntegrationError
        if isinstance(exc, TrackingIntegrationError):
            db.rollback()
            raise SOConflictError(str(exc)) from exc
        if not isinstance(exc, IntegrityError):
            raise
        db.rollback()
        if idem_key is not None:
            replay = _find_goods_issue_replay(
                db, company_id=so.company_id, so_number=so.so_number, idempotency_key=idem_key, fingerprint=fingerprint
            )
            if replay is not None:
                return replay
        raise SOConflictError("Could not post goods issue due to a concurrent conflict.") from exc

    loaded = db.execute(
        select(GoodsIssue)
        .where(GoodsIssue.id == gi.id)
        .options(
            joinedload(GoodsIssue.warehouse),
            joinedload(GoodsIssue.issued_by),
            selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
        )
    ).unique().scalar_one()
    return _build_gi_out(loaded, so_number=so.so_number)


def list_sales_orders(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    search: str | None = None,
    status_filter: str | None = None,
    customer_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    order_date_from: date | None = None,
    order_date_to: date | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedSOResponse[SalesOrderListItemOut]:
    if warehouse_id is not None:
        _validate_wh_scope(warehouse_id, allowed_warehouse_ids)

    stmt = select(SalesOrder)
    if company_id is not None:
        stmt = stmt.where(SalesOrder.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(SalesOrder.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedSOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(SalesOrder.warehouse_id.in_(allowed_warehouse_ids))
    if status_filter:
        stmt = stmt.where(SalesOrder.status == status_filter)
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)
    if order_date_from is not None:
        stmt = stmt.where(SalesOrder.order_date >= order_date_from)
    if order_date_to is not None:
        stmt = stmt.where(SalesOrder.order_date <= order_date_to)
    if product_id is not None:
        stmt = stmt.where(
            SalesOrder.id.in_(
                select(SalesOrderLine.sales_order_id).where(SalesOrderLine.product_id == product_id)
            )
        )
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.join(Customer, Customer.id == SalesOrder.customer_id).where(
            or_(SalesOrder.so_number.ilike(pat), Customer.name.ilike(pat), Customer.code.ilike(pat))
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "created_at": SalesOrder.created_at,
        "order_date": SalesOrder.order_date,
        "so_number": SalesOrder.so_number,
        "grand_total": SalesOrder.grand_total,
        "status": SalesOrder.status,
    }
    col = sort_map.get(sort_by, SalesOrder.created_at)
    order_clause = col.asc() if sort_dir.lower() == "asc" else col.desc()

    rows = list(
        db.execute(
            stmt.options(
                joinedload(SalesOrder.customer),
                joinedload(SalesOrder.warehouse),
                joinedload(SalesOrder.created_by),
                joinedload(SalesOrder.approved_by),
                selectinload(SalesOrder.lines),
            )
            .order_by(order_clause, SalesOrder.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedSOResponse(items=[_build_so_list_item(r) for r in rows], total=total, page=page, page_size=page_size)


def get_sales_order_detail(
    db: Session,
    *,
    so_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> SalesOrderDetailOut:
    so = db.execute(_so_detail_query(so_id)).unique().scalar_one_or_none()
    if so is None:
        raise SONotFoundError("Sales order not found.")
    if company_id is not None and so.company_id != company_id:
        raise SONotFoundError("Sales order not found.")
    _validate_wh_scope(so.warehouse_id, allowed_warehouse_ids)
    return _build_so_detail(so)


def list_goods_issues(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    so_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedSOResponse[GoodsIssueOut]:
    if warehouse_id is not None:
        _validate_wh_scope(warehouse_id, allowed_warehouse_ids)

    stmt = select(GoodsIssue).join(SalesOrder, SalesOrder.id == GoodsIssue.sales_order_id)
    if company_id is not None:
        stmt = stmt.where(GoodsIssue.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(GoodsIssue.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedSOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(GoodsIssue.warehouse_id.in_(allowed_warehouse_ids))
    if so_id is not None:
        stmt = stmt.where(GoodsIssue.sales_order_id == so_id)
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)
    if date_from is not None:
        stmt = stmt.where(GoodsIssue.issue_date >= datetime(date_from.year, date_from.month, date_from.day, tzinfo=timezone.utc))
    if date_to is not None:
        stmt = stmt.where(GoodsIssue.issue_date <= datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59, 999999, tzinfo=timezone.utc))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(GoodsIssue.sales_order),
                joinedload(GoodsIssue.warehouse),
                joinedload(GoodsIssue.issued_by),
                selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
            )
            .order_by(GoodsIssue.issue_date.desc(), GoodsIssue.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedSOResponse(
        items=[_build_gi_out(g, so_number=g.sales_order.so_number) for g in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_goods_issue_detail(
    db: Session,
    *,
    issue_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> GoodsIssueOut:
    gi = db.execute(
        select(GoodsIssue)
        .where(GoodsIssue.id == issue_id)
        .options(
            joinedload(GoodsIssue.sales_order),
            joinedload(GoodsIssue.warehouse),
            joinedload(GoodsIssue.issued_by),
            selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
        )
    ).unique().scalar_one_or_none()
    if gi is None:
        raise SONotFoundError("Goods issue not found.")
    if company_id is not None and gi.company_id != company_id:
        raise SONotFoundError("Goods issue not found.")
    _validate_wh_scope(gi.warehouse_id, allowed_warehouse_ids)
    return _build_gi_out(gi, so_number=gi.sales_order.so_number)


def get_sales_history(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    customer_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> SalesHistorySummaryOut:
    data = list_sales_orders(
        db,
        company_id=company_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        order_date_from=date_from,
        order_date_to=date_to,
        page=page,
        page_size=page_size,
    )
    amt_stmt = select(func.coalesce(func.sum(SalesOrder.grand_total), 0)).where(SalesOrder.status != "CANCELLED")
    if company_id is not None:
        amt_stmt = amt_stmt.where(SalesOrder.company_id == company_id)
    if warehouse_id is not None:
        amt_stmt = amt_stmt.where(SalesOrder.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return SalesHistorySummaryOut(so_count=0, total_amount="0.00", currency_code="INR", items=[], total=0, page=page, page_size=page_size)
        amt_stmt = amt_stmt.where(SalesOrder.warehouse_id.in_(allowed_warehouse_ids))
    if customer_id is not None:
        amt_stmt = amt_stmt.where(SalesOrder.customer_id == customer_id)
    if date_from is not None:
        amt_stmt = amt_stmt.where(SalesOrder.order_date >= date_from)
    if date_to is not None:
        amt_stmt = amt_stmt.where(SalesOrder.order_date <= date_to)

    total_amt = Decimal(str(db.scalar(amt_stmt) or 0)).quantize(Q2, rounding=ROUND_HALF_UP)
    currency = data.items[0].currency_code if data.items else "INR"
    return SalesHistorySummaryOut(
        so_count=data.total,
        total_amount=_fmt2(total_amt),
        currency_code=currency,
        items=data.items,
        total=data.total,
        page=data.page,
        page_size=data.page_size,
    )


def get_product_sales_history(
    db: Session,
    *,
    product_id: uuid.UUID,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedSOResponse[ProductSalesHistoryItemOut]:
    stmt = (
        select(SalesOrderLine)
        .join(SalesOrder, SalesOrder.id == SalesOrderLine.sales_order_id)
        .where(SalesOrderLine.product_id == product_id)
    )
    if company_id is not None:
        stmt = stmt.where(SalesOrder.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedSOResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(SalesOrder.warehouse_id.in_(allowed_warehouse_ids))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.execute(
            stmt.options(
                joinedload(SalesOrderLine.sales_order).joinedload(SalesOrder.customer),
                joinedload(SalesOrderLine.sales_order).joinedload(SalesOrder.warehouse),
            )
            .order_by(SalesOrder.order_date.desc(), SalesOrder.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return PaginatedSOResponse(
        items=[
            ProductSalesHistoryItemOut(
                sales_order_id=ln.sales_order.id,
                so_number=ln.sales_order.so_number,
                order_date=ln.sales_order.order_date,
                status=ln.sales_order.status,  # type: ignore[arg-type]
                customer=_customer_ref(ln.sales_order.customer),
                warehouse=_warehouse_ref(ln.sales_order.warehouse),
                currency_code=ln.sales_order.currency_code,
                ordered_qty=_fmt4(ln.ordered_qty),
                fulfilled_qty=_fmt4(ln.fulfilled_qty),
                unit_price=_fmt6(ln.unit_price),
                line_total=_fmt2(ln.line_total),
            )
            for ln in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_reservation_reconciliation(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
) -> ReservationReconciliationResultOut:
    bal_stmt = select(InventoryBalance).options(
        joinedload(InventoryBalance.warehouse),
        joinedload(InventoryBalance.product),
    )
    if company_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.company_id == company_id)
    if warehouse_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    balances = {(b.company_id, b.warehouse_id, b.product_id): b for b in db.scalars(bal_stmt).all()}

    so_stmt = (
        select(SalesOrderLine, SalesOrder.warehouse_id)
        .join(SalesOrder, SalesOrder.id == SalesOrderLine.sales_order_id)
        .where(SalesOrder.status.in_(("APPROVED", "PARTIALLY_FULFILLED")))
    )
    if company_id is not None:
        so_stmt = so_stmt.where(SalesOrder.company_id == company_id)
    if warehouse_id is not None:
        so_stmt = so_stmt.where(SalesOrder.warehouse_id == warehouse_id)

    so_res: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], Decimal] = {}
    for ln, wh_id in db.execute(so_stmt).all():
        rq = Decimal(ln.reserved_qty).quantize(Q4)
        if rq > ZERO4:
            key = (ln.company_id, wh_id, ln.product_id)
            so_res[key] = (so_res.get(key, ZERO4) + rq).quantize(Q4, rounding=ROUND_HALF_UP)

    all_keys = sorted(set(balances.keys()) | set(so_res.keys()), key=lambda k: (str(k[0]), str(k[1]), str(k[2])))
    items: list[ReservationReconciliationItemOut] = []
    mismatched = 0
    for key in all_keys:
        cid, wh_id, pid = key
        bal = balances.get(key)
        bal_res = Decimal(bal.reserved_qty).quantize(Q4) if bal else ZERO4
        exp_res = so_res.get(key, ZERO4)
        diff = (bal_res - exp_res).quantize(Q4)
        ok = diff == ZERO4
        if not ok:
            mismatched += 1
        wh_code = bal.warehouse.code if bal else (db.scalar(select(Warehouse.code).where(Warehouse.id == wh_id)) or "")
        sku = bal.product.sku if bal else (db.scalar(select(Product.sku).where(Product.id == pid)) or "")
        items.append(
            ReservationReconciliationItemOut(
                company_id=cid,
                warehouse_id=wh_id,
                product_id=pid,
                warehouse_code=wh_code,
                product_sku=sku,
                balance_reserved_qty=_fmt4(bal_res),
                so_reserved_qty=_fmt4(exp_res),
                difference=_fmt4(diff),
                is_reconciled=ok,
            )
        )
    return ReservationReconciliationResultOut(
        checked_pairs=len(items),
        mismatched_count=mismatched,
        items=items,
    )
