"""Perpetual Costing & Moving Weighted Average Cost (WAC) valuation service (G-06).

Guarantees:
- Uses pure Decimal arithmetic with 6 decimal places for unit costs and total values.
- Moving Weighted Average formula on incoming receipt:
    new_avg = ((existing_qty * existing_avg) + (received_qty * unit_cost)) / new_qty
- Outgoing issues record COGS using the carrying average cost at issue time and never
  recalculate historical COGS after future receipts.
- Existing inventory without reliable historical cost stays explicitly flagged
  (`is_valued=False`, `average_unit_cost=None`) until an authorized opening cost is set.
- Every valuation movement is linked to its StockLedgerEntry via unique FK + idempotency key.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    InventoryBalance,
    InventoryCostBalance,
    InventoryValuationMovement,
    Product,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.valuation import (
    OpeningCostIn,
    PaginatedValuationMovementsOut,
    ValuationBalanceOut,
    ValuationMovementOut,
    ValuationSummaryOut,
    WarehouseValuationOut,
)
from app.services.audit_service import record_audit_event
from app.services.company_settings_service import get_effective_company_defaults
from app.services.inventory_service import (
    InventoryConflictError,
    InventoryForbiddenError,
    InventoryNotFoundError,
    Q4,
    ZERO,
    _fmt,
    _is_postgres,
    _validate_warehouse_scope,
)

Q6 = Decimal("0.000001")
ZERO6 = Decimal("0.000000")

VALUATION_ADMIN_ROLES: frozenset[str] = frozenset(
    {UserRole.SUPERADMIN.value, UserRole.COMPANY_ADMIN.value}
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt6(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return f"{Decimal(val).quantize(Q6, rounding=ROUND_HALF_UP):.6f}"


def _get_or_create_cost_balance(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    currency: str | None = None,
) -> InventoryCostBalance:
    stmt = select(InventoryCostBalance).where(
        InventoryCostBalance.company_id == company_id,
        InventoryCostBalance.warehouse_id == warehouse_id,
        InventoryCostBalance.product_id == product_id,
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    cb = db.execute(stmt).scalar_one_or_none()
    if cb is None:
        resolved_currency = currency or get_effective_company_defaults(db, company_id).base_currency
        cb = InventoryCostBalance(
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            average_unit_cost=None,
            total_value=None,
            currency=resolved_currency,
            is_valued=False,
            updated_at=_utc_now(),
        )
        db.add(cb)
        db.flush()
    return cb


def apply_incoming_cost(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    existing_qty: Decimal,
    received_qty: Decimal,
    unit_cost: Decimal,
    movement_type: str,
    stock_ledger_entry_id: uuid.UUID | None = None,
    source_reference: str | None = None,
    idempotency_key: str | None = None,
    actor: User | None = None,
    currency: str | None = None,
) -> InventoryValuationMovement:
    """Update Moving Weighted Average Cost for an incoming movement (same transaction)."""
    if idempotency_key:
        existing_mov = db.execute(
            select(InventoryValuationMovement).where(
                InventoryValuationMovement.company_id == company_id,
                InventoryValuationMovement.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing_mov is not None:
            return existing_mov

    qty = Decimal(received_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    prev_qty = Decimal(existing_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    cost = Decimal(unit_cost).quantize(Q6, rounding=ROUND_HALF_UP)
    new_qty = (prev_qty + qty).quantize(Q4, rounding=ROUND_HALF_UP)

    cb = _get_or_create_cost_balance(
        db,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        currency=currency,
    )

    if prev_qty <= ZERO or not cb.is_valued or cb.average_unit_cost is None:
        new_avg = cost
    else:
        prev_avg = Decimal(cb.average_unit_cost)
        new_avg = (((prev_qty * prev_avg) + (qty * cost)) / new_qty).quantize(
            Q6, rounding=ROUND_HALF_UP
        )

    movement_value = (qty * cost).quantize(Q6, rounding=ROUND_HALF_UP)
    cb.average_unit_cost = new_avg
    cb.total_value = (new_qty * new_avg).quantize(Q6, rounding=ROUND_HALF_UP)
    cb.is_valued = True
    cb.updated_at = _utc_now()
    db.add(cb)

    mov = InventoryValuationMovement(
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        stock_ledger_entry_id=stock_ledger_entry_id,
        movement_type=movement_type,
        quantity=qty,
        unit_cost=cost,
        total_value=movement_value,
        currency=cb.currency,
        source_reference=source_reference,
        idempotency_key=idempotency_key,
        created_by_id=actor.id if actor else None,
        created_at=_utc_now(),
    )
    db.add(mov)
    db.flush()
    return mov


def apply_outgoing_cost(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    new_qty: Decimal,
    issued_qty: Decimal,
    movement_type: str,
    stock_ledger_entry_id: uuid.UUID | None = None,
    source_reference: str | None = None,
    idempotency_key: str | None = None,
    actor: User | None = None,
) -> InventoryValuationMovement | None:
    """Record COGS / outgoing valuation at carrying WAC without recalculating history."""
    if idempotency_key:
        existing_mov = db.execute(
            select(InventoryValuationMovement).where(
                InventoryValuationMovement.company_id == company_id,
                InventoryValuationMovement.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing_mov is not None:
            return existing_mov

    cb = _get_or_create_cost_balance(
        db, company_id=company_id, warehouse_id=warehouse_id, product_id=product_id
    )
    if not cb.is_valued or cb.average_unit_cost is None:
        return None

    qty = Decimal(issued_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    avg = Decimal(cb.average_unit_cost).quantize(Q6, rounding=ROUND_HALF_UP)
    remaining_qty = Decimal(new_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    movement_value = -(qty * avg).quantize(Q6, rounding=ROUND_HALF_UP)

    cb.total_value = max(ZERO6, (remaining_qty * avg).quantize(Q6, rounding=ROUND_HALF_UP))
    if remaining_qty <= ZERO:
        cb.total_value = ZERO6
    cb.updated_at = _utc_now()
    db.add(cb)

    mov = InventoryValuationMovement(
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        stock_ledger_entry_id=stock_ledger_entry_id,
        movement_type=movement_type,
        quantity=-qty,
        unit_cost=avg,
        total_value=movement_value,
        currency=cb.currency,
        source_reference=source_reference,
        idempotency_key=idempotency_key,
        created_by_id=actor.id if actor else None,
        created_at=_utc_now(),
    )
    db.add(mov)
    db.flush()
    return mov


def get_valuation_unit_cost_for_ledger_entry(
    db: Session,
    *,
    company_id: uuid.UUID,
    stock_ledger_entry_id: uuid.UUID | None,
) -> Decimal | None:
    """Return the exact recorded unit cost for a prior StockLedgerEntry, if valued."""
    if stock_ledger_entry_id is None:
        return None
    val = db.execute(
        select(InventoryValuationMovement.unit_cost).where(
            InventoryValuationMovement.company_id == company_id,
            InventoryValuationMovement.stock_ledger_entry_id == stock_ledger_entry_id,
        )
    ).scalar_one_or_none()
    return Decimal(val).quantize(Q6, rounding=ROUND_HALF_UP) if val is not None else None


def get_transfer_dispatch_unit_cost(
    db: Session,
    *,
    company_id: uuid.UUID,
    source_warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    transfer_number: str,
) -> Decimal | None:
    """Return the recorded TRANSFER_OUT unit cost for a transfer + product, if valued."""
    val = db.execute(
        select(InventoryValuationMovement.unit_cost)
        .where(
            InventoryValuationMovement.company_id == company_id,
            InventoryValuationMovement.warehouse_id == source_warehouse_id,
            InventoryValuationMovement.product_id == product_id,
            InventoryValuationMovement.movement_type == "TRANSFER_OUT",
            InventoryValuationMovement.source_reference.like(f"{transfer_number}%"),
        )
        .order_by(InventoryValuationMovement.created_at.desc(), InventoryValuationMovement.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return Decimal(val).quantize(Q6, rounding=ROUND_HALF_UP) if val is not None else None


def apply_reversal_cost(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    original_ledger_entry_id: uuid.UUID | None,
    reversal_qty_delta: Decimal,
    new_qty: Decimal,
    stock_ledger_entry_id: uuid.UUID | None = None,
    source_reference: str | None = None,
    idempotency_key: str | None = None,
    actor: User | None = None,
) -> InventoryValuationMovement | None:
    """Create a compensating REVERSAL valuation movement matching an original ledger entry.

    - Negative ``reversal_qty_delta`` (GRN reversal): subtracts exact original receipt value.
    - Positive ``reversal_qty_delta`` (GI reversal): restores exact original issue cost.
    - If the original ledger entry was unvalued, no fabricated zero-cost movement is created.
    """
    if idempotency_key:
        existing_mov = db.execute(
            select(InventoryValuationMovement).where(
                InventoryValuationMovement.company_id == company_id,
                InventoryValuationMovement.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing_mov is not None:
            return existing_mov

    orig_unit_cost = get_valuation_unit_cost_for_ledger_entry(
        db, company_id=company_id, stock_ledger_entry_id=original_ledger_entry_id
    )
    if orig_unit_cost is None:
        return None

    cb = _get_or_create_cost_balance(
        db, company_id=company_id, warehouse_id=warehouse_id, product_id=product_id
    )
    qty_delta = Decimal(reversal_qty_delta).quantize(Q4, rounding=ROUND_HALF_UP)
    remaining_qty = Decimal(new_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    movement_value = (qty_delta * orig_unit_cost).quantize(Q6, rounding=ROUND_HALF_UP)

    prev_val = Decimal(cb.total_value) if cb.is_valued and cb.total_value is not None else ZERO6
    new_total_val = max(ZERO6, (prev_val + movement_value).quantize(Q6, rounding=ROUND_HALF_UP))

    if remaining_qty <= ZERO:
        cb.total_value = ZERO6
        # Keep last known average unit cost on zero qty (no divide by zero)
    else:
        cb.total_value = new_total_val
        cb.average_unit_cost = (new_total_val / remaining_qty).quantize(Q6, rounding=ROUND_HALF_UP)
        cb.is_valued = True
    cb.updated_at = _utc_now()
    db.add(cb)

    mov = InventoryValuationMovement(
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        stock_ledger_entry_id=stock_ledger_entry_id,
        movement_type="REVERSAL",
        quantity=qty_delta,
        unit_cost=orig_unit_cost,
        total_value=movement_value,
        currency=cb.currency,
        source_reference=source_reference,
        idempotency_key=idempotency_key,
        created_by_id=actor.id if actor else None,
        created_at=_utc_now(),
    )
    db.add(mov)
    db.flush()
    return mov


def set_opening_cost(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: OpeningCostIn,
    actor: User,
) -> ValuationBalanceOut:
    """Explicitly set an approved opening unit cost for existing unvalued inventory."""
    if actor.role not in VALUATION_ADMIN_ROLES:
        raise InventoryForbiddenError("Only Super Admin or Company Admin can set opening valuations.")

    bal = db.execute(
        select(InventoryBalance)
        .options(joinedload(InventoryBalance.warehouse), joinedload(InventoryBalance.product))
        .where(
            InventoryBalance.company_id == company_id,
            InventoryBalance.warehouse_id == payload.warehouse_id,
            InventoryBalance.product_id == payload.product_id,
        )
    ).scalar_one_or_none()
    if bal is None:
        raise InventoryNotFoundError("Inventory balance not found for this warehouse and product.")

    currency = payload.currency.upper() if payload.currency else get_effective_company_defaults(db, company_id).base_currency
    cb = _get_or_create_cost_balance(
        db,
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        product_id=payload.product_id,
        currency=currency,
    )
    if cb.is_valued:
        raise InventoryConflictError("This item already has a carrying valuation. Opening cost can only be set once.")

    on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
    unit_cost = Decimal(payload.unit_cost).quantize(Q6, rounding=ROUND_HALF_UP)
    total_val = (on_hand * unit_cost).quantize(Q6, rounding=ROUND_HALF_UP)

    cb.average_unit_cost = unit_cost
    cb.total_value = total_val
    cb.currency = currency
    cb.is_valued = True
    cb.updated_at = _utc_now()
    db.add(cb)

    db.add(
        InventoryValuationMovement(
            company_id=company_id,
            warehouse_id=payload.warehouse_id,
            product_id=payload.product_id,
            movement_type="OPENING_VALUATION",
            quantity=on_hand,
            unit_cost=unit_cost,
            total_value=total_val,
            currency=currency,
            source_reference=payload.notes or "Approved opening valuation",
            idempotency_key=f"open_val:{company_id}:{payload.warehouse_id}:{payload.product_id}",
            created_by_id=actor.id,
            created_at=_utc_now(),
        )
    )
    record_audit_event(
        db,
        action="valuation.opening_cost.set",
        entity_type="inventory_cost_balance",
        entity_id=cb.id,
        entity_label=f"{bal.warehouse.code} / {bal.product.sku}",
        actor=actor,
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        changes={
            "after": {
                "average_unit_cost": _fmt6(unit_cost),
                "total_value": _fmt6(total_val),
                "currency": currency,
            }
        },
        commit=False,
    )
    db.commit()

    return ValuationBalanceOut(
        warehouse_id=bal.warehouse_id,
        warehouse_code=bal.warehouse.code,
        warehouse_name=bal.warehouse.name,
        product_id=bal.product_id,
        product_sku=bal.product.sku,
        product_name=bal.product.name,
        on_hand_qty=_fmt(on_hand),
        average_unit_cost=_fmt6(unit_cost),
        total_value=_fmt6(total_val),
        currency=currency,
        is_valued=True,
    )


def get_valuation_summary(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> ValuationSummaryOut:
    default_currency = get_effective_company_defaults(db, company_id).base_currency if company_id else "INR"
    stmt = (
        select(InventoryBalance)
        .options(joinedload(InventoryBalance.warehouse), joinedload(InventoryBalance.product))
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return ValuationSummaryOut(
                currency=default_currency,
                total_inventory_value="0.000000",
                total_cogs="0.000000",
                valued_sku_count=0,
                unvalued_sku_count=0,
                warehouses=[],
                items=[],
            )
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
        stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)

    balances = list(db.scalars(stmt).all())
    cost_map: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], InventoryCostBalance] = {}
    if balances:
        cb_stmt = select(InventoryCostBalance)
        if company_id is not None:
            cb_stmt = cb_stmt.where(InventoryCostBalance.company_id == company_id)
        for cb in db.scalars(cb_stmt).all():
            cost_map[(cb.company_id, cb.warehouse_id, cb.product_id)] = cb

    items: list[ValuationBalanceOut] = []
    wh_agg: dict[uuid.UUID, dict] = {}
    total_val = ZERO6
    valued_count = 0
    unvalued_count = 0

    for bal in balances:
        cb = cost_map.get((bal.company_id, bal.warehouse_id, bal.product_id))
        on_hand = Decimal(bal.on_hand_qty).quantize(Q4, rounding=ROUND_HALF_UP)
        is_valued = bool(cb and cb.is_valued and cb.average_unit_cost is not None)
        avg = Decimal(cb.average_unit_cost).quantize(Q6, rounding=ROUND_HALF_UP) if is_valued else None
        val = (on_hand * avg).quantize(Q6, rounding=ROUND_HALF_UP) if avg is not None else None
        curr = cb.currency if cb else default_currency

        if is_valued and val is not None:
            valued_count += 1
            total_val = (total_val + val).quantize(Q6, rounding=ROUND_HALF_UP)
        elif on_hand > ZERO:
            unvalued_count += 1

        entry = wh_agg.setdefault(
            bal.warehouse_id,
            {
                "warehouse_id": bal.warehouse_id,
                "warehouse_code": bal.warehouse.code,
                "warehouse_name": bal.warehouse.name,
                "total_value": ZERO6,
                "valued_items": 0,
                "unvalued_items": 0,
                "currency": curr,
            },
        )
        if is_valued and val is not None:
            entry["total_value"] = (entry["total_value"] + val).quantize(Q6, rounding=ROUND_HALF_UP)
            entry["valued_items"] += 1
        elif on_hand > ZERO:
            entry["unvalued_items"] += 1

        items.append(
            ValuationBalanceOut(
                warehouse_id=bal.warehouse_id,
                warehouse_code=bal.warehouse.code,
                warehouse_name=bal.warehouse.name,
                product_id=bal.product_id,
                product_sku=bal.product.sku,
                product_name=bal.product.name,
                on_hand_qty=_fmt(on_hand),
                average_unit_cost=_fmt6(avg),
                total_value=_fmt6(val),
                currency=curr,
                is_valued=is_valued,
            )
        )

    cogs_stmt = select(func.coalesce(func.sum(-InventoryValuationMovement.total_value), 0)).where(
        InventoryValuationMovement.movement_type == "SALES_ISSUE"
    )
    if company_id is not None:
        cogs_stmt = cogs_stmt.where(InventoryValuationMovement.company_id == company_id)
    if warehouse_id is not None:
        cogs_stmt = cogs_stmt.where(InventoryValuationMovement.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        cogs_stmt = cogs_stmt.where(InventoryValuationMovement.warehouse_id.in_(allowed_warehouse_ids))
    total_cogs = Decimal(str(db.scalar(cogs_stmt) or 0)).quantize(Q6, rounding=ROUND_HALF_UP)

    return ValuationSummaryOut(
        currency=default_currency,
        total_inventory_value=_fmt6(total_val) or "0.000000",
        total_cogs=_fmt6(total_cogs) or "0.000000",
        valued_sku_count=valued_count,
        unvalued_sku_count=unvalued_count,
        warehouses=[
            WarehouseValuationOut(
                warehouse_id=v["warehouse_id"],
                warehouse_code=v["warehouse_code"],
                warehouse_name=v["warehouse_name"],
                total_value=_fmt6(v["total_value"]) or "0.000000",
                valued_items=v["valued_items"],
                unvalued_items=v["unvalued_items"],
                currency=v["currency"],
            )
            for v in sorted(wh_agg.values(), key=lambda x: x["warehouse_code"])
        ],
        items=sorted(items, key=lambda x: (x.warehouse_code, x.product_sku)),
    )


def list_valuation_movements(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedValuationMovementsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    base = select(InventoryValuationMovement)
    if company_id is not None:
        base = base.where(InventoryValuationMovement.company_id == company_id)
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return PaginatedValuationMovementsOut(items=[], total=0, page=page, page_size=page_size, total_pages=0)
        base = base.where(InventoryValuationMovement.warehouse_id.in_(allowed_warehouse_ids))
    if warehouse_id is not None:
        _validate_warehouse_scope(warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids)
        base = base.where(InventoryValuationMovement.warehouse_id == warehouse_id)
    if product_id is not None:
        base = base.where(InventoryValuationMovement.product_id == product_id)

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = list(
        db.scalars(
            base.options(
                joinedload(InventoryValuationMovement.warehouse),
                joinedload(InventoryValuationMovement.product),
            )
            .order_by(InventoryValuationMovement.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedValuationMovementsOut(
        items=[
            ValuationMovementOut(
                id=m.id,
                warehouse_code=m.warehouse.code,
                product_sku=m.product.sku,
                product_name=m.product.name,
                movement_type=m.movement_type,
                quantity=_fmt(m.quantity),
                unit_cost=_fmt6(m.unit_cost) or "0.000000",
                total_value=_fmt6(m.total_value) or "0.000000",
                currency=m.currency,
                source_reference=m.source_reference,
                created_at=m.created_at,
            )
            for m in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )
