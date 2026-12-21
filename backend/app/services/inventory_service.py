import hashlib
import json
import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Category,
    Company,
    GoodsIssue,
    GoodsReceipt,
    InventoryBalance,
    Product,
    StockAdjustment,
    StockAdjustmentLine,
    StockLedgerEntry,
    StockTransfer,
    StockTransferDispatch,
    StockTransferReceipt,
    User,
    Warehouse,
)
from app.schemas.inventory import (
    InventoryBalanceItemOut,
    InventoryDetailOut,
    InventoryProductRefOut,
    InventoryReconciliationItemOut,
    InventoryReconciliationResultOut,
    InventorySummaryOut,
    InventoryUserRefOut,
    InventoryWarehouseRefOut,
    PaginatedResponse,
    ProductInventoryViewOut,
    StockAdjustmentResultOut,
    StockLedgerItemOut,
    StockStatus,
    UomTotalOut,
    WarehouseInventoryViewOut,
    WarehouseStockSummaryOut,
)

Q4 = Decimal("0.0001")
ZERO = Decimal("0.0000")
MAX_BACKDATE_DAYS = 365
MAX_FUTURE_SKEW = timedelta(minutes=5)

# Matches discrete units in frontend/src/config/units.ts
DISCRETE_UOMS: frozenset[str] = frozenset(
    {
        "Piece (pcs)",
        "Unit (unit)",
        "Pair (pair)",
        "Set (set)",
        "Dozen (dozen)",
        "Box",
        "Pack",
        "Carton",
        "Bag",
        "Bottle",
        "Roll",
        "Pallet",
        "Bundle",
    }
)


class InventoryError(Exception):
    """Base error for inventory operations carrying an HTTP status code."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class InventoryNotFoundError(InventoryError):
    def __init__(self, message: str = "Inventory record not found.") -> None:
        super().__init__(message, status_code=404)


class InventoryConflictError(InventoryError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


class InventoryValidationError(InventoryError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class InventoryForbiddenError(InventoryError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fmt(val: Decimal | None) -> str:
    if val is None:
        return "0.0000"
    return f"{Decimal(val).quantize(Q4):.4f}"


def _fmt_opt(val: Decimal | None) -> str | None:
    if val is None:
        return None
    d = Decimal(val).quantize(Q4)
    return f"{d:.4f}"


_DB_TO_API_MOVEMENT_TYPE: dict[str, str] = {
    "ADJUSTMENT_REVERSAL": "REVERSAL",
    "PURCHASE_RECEIPT": "GOODS_RECEIPT",
    "SALES_RETURN": "RETURN_IN",
}

_API_TO_DB_MOVEMENT_TYPE: dict[str, str] = {
    "REVERSAL": "ADJUSTMENT_REVERSAL",
    "GOODS_RECEIPT": "PURCHASE_RECEIPT",
    "RETURN_IN": "SALES_RETURN",
}


def _map_movement_type_out(db_movement_type: str) -> str:
    return _DB_TO_API_MOVEMENT_TYPE.get(db_movement_type, db_movement_type)


def _map_movement_type_filter(api_movement_type: str) -> str:
    return _API_TO_DB_MOVEMENT_TYPE.get(api_movement_type, api_movement_type)


def _compute_stock_status(on_hand: Decimal, available: Decimal, threshold: Decimal) -> StockStatus:
    if on_hand <= ZERO:
        return "out_of_stock"
    if threshold > ZERO and available <= threshold:
        return "low_stock"
    return "in_stock"


def _validate_transaction_date(txn_date: datetime) -> datetime:
    utc_dt = _ensure_utc(txn_date)
    now = _utc_now()
    if utc_dt > now + MAX_FUTURE_SKEW:
        raise InventoryValidationError("Transaction date cannot be in the future.")
    if utc_dt < now - timedelta(days=MAX_BACKDATE_DAYS):
        raise InventoryValidationError(
            f"Transaction date cannot be more than {MAX_BACKDATE_DAYS} days in the past."
        )
    return utc_dt


def _validate_discrete_quantity(qty: Decimal, unit_of_measure: str) -> None:
    if unit_of_measure in DISCRETE_UOMS and qty != qty.to_integral_value():
        raise InventoryValidationError(
            f"Fractional quantities are not allowed for discrete unit '{unit_of_measure}'."
        )


def _normalize_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        return None
    if len(cleaned) > 128:
        raise InventoryValidationError("Idempotency-Key must be at most 128 characters.")
    return cleaned


def _compute_fingerprint(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _generate_adjustment_number(prefix: str, txn_date: datetime) -> str:
    date_part = txn_date.strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"{prefix}-{date_part}-{suffix}"


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _init_balance_row_if_missing(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
) -> None:
    now = _utc_now()
    values = {
        "id": uuid.uuid4(),
        "company_id": company_id,
        "warehouse_id": warehouse_id,
        "product_id": product_id,
        "on_hand_qty": ZERO,
        "reserved_qty": ZERO,
        "incoming_qty": ZERO,
        "low_stock_threshold": ZERO,
        "created_at": now,
        "updated_at": now,
    }
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "sqlite"
    if dialect_name == "postgresql":
        stmt = pg_insert(InventoryBalance).values(**values).on_conflict_do_nothing(
            index_elements=["company_id", "warehouse_id", "product_id"]
        )
        db.execute(stmt)
    else:
        stmt = sqlite_insert(InventoryBalance).values(**values).on_conflict_do_nothing(
            index_elements=["company_id", "warehouse_id", "product_id"]
        )
        db.execute(stmt)
    db.flush()


def _lock_balance_row(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
) -> InventoryBalance:
    _init_balance_row_if_missing(
        db,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
    )
    stmt = (
        select(InventoryBalance)
        .where(
            InventoryBalance.company_id == company_id,
            InventoryBalance.warehouse_id == warehouse_id,
            InventoryBalance.product_id == product_id,
        )
        .execution_options(populate_existing=True)
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    balance = db.execute(stmt).scalar_one()
    return balance


def _validate_warehouse_scope(
    *,
    warehouse_id: uuid.UUID,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> None:
    if allowed_warehouse_ids is not None and warehouse_id not in set(allowed_warehouse_ids):
        raise InventoryNotFoundError("Warehouse not found.")


def _load_active_entities_for_write(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> tuple[Company, Warehouse, Product]:
    _validate_warehouse_scope(
        warehouse_id=warehouse_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    company = db.scalar(select(Company).where(Company.id == company_id))
    if company is None:
        raise InventoryNotFoundError("Company not found.")
    if not company.is_active:
        raise InventoryValidationError("Cannot modify inventory for a deactivated company.")

    warehouse = db.scalar(
        select(Warehouse).where(
            Warehouse.id == warehouse_id,
            Warehouse.company_id == company_id,
        )
    )
    if warehouse is None:
        raise InventoryNotFoundError("Warehouse not found.")
    if not warehouse.is_active:
        raise InventoryValidationError("Cannot post stock movements for an inactive warehouse.")

    product = db.scalar(
        select(Product)
        .options(joinedload(Product.category))
        .where(
            Product.id == product_id,
            Product.company_id == company_id,
        )
    )
    if product is None:
        raise InventoryNotFoundError("Product not found.")
    if not product.is_active:
        raise InventoryValidationError("Cannot post stock movements for an inactive product.")

    return company, warehouse, product


def _product_ref(product: Product) -> InventoryProductRefOut:
    return InventoryProductRefOut(
        id=product.id,
        name=product.name,
        sku=product.sku,
        unit_of_measure=product.unit_of_measure,
        barcode=product.barcode,
        category_id=product.category_id,
        category_name=product.category.name if product.category else None,
        is_active=product.is_active,
    )


def _warehouse_ref(warehouse: Warehouse) -> InventoryWarehouseRefOut:
    return InventoryWarehouseRefOut(
        id=warehouse.id,
        name=warehouse.name,
        code=warehouse.code,
        is_active=warehouse.is_active,
    )


def _user_ref(user: User | None) -> InventoryUserRefOut | None:
    if user is None:
        return None
    return InventoryUserRefOut(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
    )


def _build_balance_item_out(
    balance: InventoryBalance,
    *,
    product: Product,
    warehouse: Warehouse,
    opening_stock_recorded: bool,
) -> InventoryBalanceItemOut:
    on_hand = Decimal(balance.on_hand_qty).quantize(Q4)
    reserved = Decimal(balance.reserved_qty).quantize(Q4)
    incoming = Decimal(balance.incoming_qty).quantize(Q4)
    available = (on_hand - reserved).quantize(Q4)
    threshold = Decimal(balance.low_stock_threshold).quantize(Q4)
    status = _compute_stock_status(on_hand, available, threshold)
    return InventoryBalanceItemOut(
        id=balance.id,
        company_id=balance.company_id,
        warehouse_id=balance.warehouse_id,
        product_id=balance.product_id,
        product=_product_ref(product),
        warehouse=_warehouse_ref(warehouse),
        on_hand_qty=_fmt(on_hand),
        reserved_qty=_fmt(reserved),
        available_qty=_fmt(available),
        incoming_qty=_fmt(incoming),
        low_stock_threshold=_fmt_opt(threshold) if threshold > ZERO else None,
        stock_status=status,
        opening_stock_recorded=opening_stock_recorded,
        updated_at=balance.updated_at,
    )


def _build_ledger_item_out(
    entry: StockLedgerEntry,
    *,
    product: Product,
    warehouse: Warehouse,
    user: User | None = None,
    reference_label: str | None = None,
    is_reversed: bool = False,
) -> StockLedgerItemOut:
    adj_status: str | None = None
    if entry.movement_type in {"ADJUSTMENT_IN", "ADJUSTMENT_OUT"}:
        adj_status = "REVERSED" if is_reversed else "POSTED"
    elif entry.movement_type in {"OPENING_STOCK", "ADJUSTMENT_REVERSAL"}:
        adj_status = "POSTED"
    return StockLedgerItemOut(
        id=entry.id,
        company_id=entry.company_id,
        warehouse_id=entry.warehouse_id,
        product_id=entry.product_id,
        product=_product_ref(product),
        warehouse=_warehouse_ref(warehouse),
        movement_type=_map_movement_type_out(entry.movement_type),  # type: ignore[arg-type]
        quantity_delta=_fmt(entry.quantity_delta),
        previous_balance=_fmt(entry.previous_on_hand),
        new_balance=_fmt(entry.new_on_hand),
        reference_type=entry.reference_type,
        reference_id=entry.reference_id,
        reference_label=reference_label,
        reason_code=entry.reason_code,
        remarks=entry.remarks,
        transaction_date=entry.transaction_date,
        created_at=entry.created_at,
        created_by=entry.created_by_id,
        created_by_user=_user_ref(user),
        reversal_of_ledger_id=entry.reversed_entry_id,
        adjustment_status=adj_status,  # type: ignore[arg-type]
    )


def _has_opening_stock_map(
    db: Session,
    pairs: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]],
) -> set[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]:
    if not pairs:
        return set()
    company_ids = {p[0] for p in pairs}
    wh_ids = {p[1] for p in pairs}
    prod_ids = {p[2] for p in pairs}
    rows = db.execute(
        select(
            StockLedgerEntry.company_id,
            StockLedgerEntry.warehouse_id,
            StockLedgerEntry.product_id,
        ).where(
            StockLedgerEntry.movement_type == "OPENING_STOCK",
            StockLedgerEntry.company_id.in_(company_ids),
            StockLedgerEntry.warehouse_id.in_(wh_ids),
            StockLedgerEntry.product_id.in_(prod_ids),
        )
    ).all()
    return {(r[0], r[1], r[2]) for r in rows}


def _load_adjustment_labels(
    db: Session, ref_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not ref_ids:
        return {}
    labels: dict[uuid.UUID, str] = {}
    for ref_id, adj_num in db.execute(
        select(StockAdjustment.id, StockAdjustment.adjustment_number).where(
            StockAdjustment.id.in_(ref_ids)
        )
    ).all():
        labels[ref_id] = adj_num
    remaining = ref_ids - set(labels.keys())
    if remaining:
        for ref_id, grn_num in db.execute(
            select(GoodsReceipt.id, GoodsReceipt.receipt_number).where(
                GoodsReceipt.id.in_(remaining)
            )
        ).all():
            labels[ref_id] = grn_num
        remaining = ref_ids - set(labels.keys())
    if remaining:
        for ref_id, gi_num in db.execute(
            select(GoodsIssue.id, GoodsIssue.issue_number).where(
                GoodsIssue.id.in_(remaining)
            )
        ).all():
            labels[ref_id] = gi_num
        remaining = ref_ids - set(labels.keys())
    if remaining:
        for ref_id, tr_num in db.execute(
            select(StockTransfer.id, StockTransfer.transfer_number).where(
                StockTransfer.id.in_(remaining)
            )
        ).all():
            labels[ref_id] = tr_num
        remaining = ref_ids - set(labels.keys())
    if remaining:
        for ref_id, disp_num, tr_num in db.execute(
            select(
                StockTransferDispatch.id,
                StockTransferDispatch.dispatch_number,
                StockTransfer.transfer_number,
            )
            .join(StockTransfer, StockTransfer.id == StockTransferDispatch.transfer_id)
            .where(StockTransferDispatch.id.in_(remaining))
        ).all():
            labels[ref_id] = f"{tr_num} / {disp_num}"
        remaining = ref_ids - set(labels.keys())
    if remaining:
        for ref_id, rec_num, tr_num in db.execute(
            select(
                StockTransferReceipt.id,
                StockTransferReceipt.receipt_number,
                StockTransfer.transfer_number,
            )
            .join(StockTransfer, StockTransfer.id == StockTransferReceipt.transfer_id)
            .where(StockTransferReceipt.id.in_(remaining))
        ).all():
            labels[ref_id] = f"{tr_num} / {rec_num}"
    return labels


def _load_reversed_entry_ids(
    db: Session, entry_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    if not entry_ids:
        return set()
    rows = db.scalars(
        select(StockLedgerEntry.reversed_entry_id).where(
            StockLedgerEntry.reversed_entry_id.in_(entry_ids)
        )
    ).all()
    return {r for r in rows if r is not None}


def _find_idempotent_replay(
    db: Session,
    *,
    company_id: uuid.UUID,
    idempotency_key: str,
    fingerprint: str,
) -> StockAdjustmentResultOut | None:
    existing_adj = db.scalar(
        select(StockAdjustment).where(
            StockAdjustment.company_id == company_id,
            StockAdjustment.idempotency_key == idempotency_key,
        )
    )
    if existing_adj is None:
        return None
    if existing_adj.request_fingerprint and existing_adj.request_fingerprint != fingerprint:
        raise InventoryConflictError(
            "Idempotency-Key has already been used with a different request payload."
        )
    ledger_entry = db.scalar(
        select(StockLedgerEntry)
        .options(
            joinedload(StockLedgerEntry.product).joinedload(Product.category),
            joinedload(StockLedgerEntry.warehouse),
            joinedload(StockLedgerEntry.created_by),
        )
        .where(
            StockLedgerEntry.company_id == company_id,
            StockLedgerEntry.idempotency_key == idempotency_key,
        )
    )
    if ledger_entry is None:
        raise InventoryConflictError("Duplicate Idempotency-Key detected.")
    balance = db.scalar(
        select(InventoryBalance).where(
            InventoryBalance.company_id == company_id,
            InventoryBalance.warehouse_id == ledger_entry.warehouse_id,
            InventoryBalance.product_id == ledger_entry.product_id,
        )
    )
    if balance is None:
        raise InventoryConflictError("Duplicate Idempotency-Key detected.")
    opening_set = _has_opening_stock_map(
        db, [(company_id, balance.warehouse_id, balance.product_id)]
    )
    is_reversed = ledger_entry.id in _load_reversed_entry_ids(db, {ledger_entry.id})
    return StockAdjustmentResultOut(
        balance=_build_balance_item_out(
            balance,
            product=ledger_entry.product,
            warehouse=ledger_entry.warehouse,
            opening_stock_recorded=(company_id, balance.warehouse_id, balance.product_id) in opening_set,
        ),
        ledger_entry=_build_ledger_item_out(
            ledger_entry,
            product=ledger_entry.product,
            warehouse=ledger_entry.warehouse,
            user=ledger_entry.created_by,
            reference_label=existing_adj.adjustment_number,
            is_reversed=is_reversed,
        ),
        replayed=True,
    )


def create_opening_stock(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    quantity: Decimal,
    transaction_date: datetime,
    remarks: str | None,
    idempotency_key: str | None,
) -> StockAdjustmentResultOut:
    cleaned_key = _normalize_idempotency_key(idempotency_key)
    txn_dt = _validate_transaction_date(transaction_date)
    qty = quantity.quantize(Q4)
    fingerprint = _compute_fingerprint(
        {
            "op": "OPENING_STOCK",
            "company_id": str(company_id),
            "warehouse_id": str(warehouse_id),
            "product_id": str(product_id),
            "quantity": str(qty),
            "remarks": remarks or "",
        }
    )

    if cleaned_key:
        replay = _find_idempotent_replay(
            db, company_id=company_id, idempotency_key=cleaned_key, fingerprint=fingerprint
        )
        if replay is not None:
            return replay

    _company, warehouse, product = _load_active_entities_for_write(
        db,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        allowed_warehouse_ids=None,
    )
    _validate_discrete_quantity(qty, product.unit_of_measure)

    balance = _lock_balance_row(
        db, company_id=company_id, warehouse_id=warehouse_id, product_id=product_id
    )

    existing_opening = db.scalar(
        select(StockLedgerEntry.id).where(
            StockLedgerEntry.company_id == company_id,
            StockLedgerEntry.warehouse_id == warehouse_id,
            StockLedgerEntry.product_id == product_id,
            StockLedgerEntry.movement_type == "OPENING_STOCK",
        )
    )
    if existing_opening is not None:
        raise InventoryConflictError(
            "Opening stock has already been recorded for this product in the selected warehouse."
        )

    existing_any = db.scalar(
        select(StockLedgerEntry.id)
        .where(
            StockLedgerEntry.company_id == company_id,
            StockLedgerEntry.warehouse_id == warehouse_id,
            StockLedgerEntry.product_id == product_id,
        )
        .limit(1)
    )
    if existing_any is not None:
        raise InventoryConflictError(
            "Opening stock cannot be recorded after stock movements already exist for this product and warehouse. Use a stock adjustment instead."
        )

    now = _utc_now()
    prev_on_hand = Decimal(balance.on_hand_qty).quantize(Q4)
    prev_reserved = Decimal(balance.reserved_qty).quantize(Q4)
    new_on_hand = (prev_on_hand + qty).quantize(Q4)

    adj_number = _generate_adjustment_number("OPN", txn_dt)
    adjustment = StockAdjustment(
        company_id=company_id,
        warehouse_id=warehouse_id,
        adjustment_number=adj_number,
        adjustment_type="OPENING_STOCK",
        status="POSTED",
        reason_code=None,
        remarks=remarks,
        transaction_date=txn_dt,
        posted_at=now,
        created_by_id=actor.id,
        posted_by_id=actor.id,
        idempotency_key=cleaned_key,
        request_fingerprint=fingerprint if cleaned_key else None,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(adjustment)
        db.flush()

        line = StockAdjustmentLine(
            adjustment_id=adjustment.id,
            company_id=company_id,
            product_id=product_id,
            quantity_delta=qty,
        )
        db.add(line)

        balance.on_hand_qty = new_on_hand
        balance.updated_at = now
        db.add(balance)

        ledger_entry = StockLedgerEntry(
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type="OPENING_STOCK",
            quantity_delta=qty,
            previous_on_hand=prev_on_hand,
            new_on_hand=new_on_hand,
            previous_reserved=prev_reserved,
            new_reserved=prev_reserved,
            reference_type="OPENING_STOCK",
            reference_id=adjustment.id,
            idempotency_key=cleaned_key,
            reason_code=None,
            remarks=remarks,
            transaction_date=txn_dt,
            created_by_id=actor.id,
            created_at=now,
        )
        db.add(ledger_entry)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if cleaned_key:
            replay = _find_idempotent_replay(
                db, company_id=company_id, idempotency_key=cleaned_key, fingerprint=fingerprint
            )
            if replay is not None:
                return replay
        raise InventoryConflictError(
            "Opening stock conflict occurred. Please retry with the current stock state."
        ) from exc

    db.refresh(balance)
    db.refresh(ledger_entry)
    return StockAdjustmentResultOut(
        balance=_build_balance_item_out(
            balance,
            product=product,
            warehouse=warehouse,
            opening_stock_recorded=True,
        ),
        ledger_entry=_build_ledger_item_out(
            ledger_entry,
            product=product,
            warehouse=warehouse,
            user=actor,
            reference_label=adj_number,
            is_reversed=False,
        ),
        replayed=False,
    )


def create_stock_adjustment(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    adjustment_type: str,
    quantity: Decimal,
    reason_code: str,
    remarks: str | None,
    transaction_date: datetime,
    reversal_of_ledger_id: uuid.UUID | None,
    idempotency_key: str | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> StockAdjustmentResultOut:
    cleaned_key = _normalize_idempotency_key(idempotency_key)
    txn_dt = _validate_transaction_date(transaction_date)
    qty = quantity.quantize(Q4)
    qty_delta = qty if adjustment_type == "INCREASE" else -qty
    movement_type = "ADJUSTMENT_IN" if adjustment_type == "INCREASE" else "ADJUSTMENT_OUT"

    fingerprint = _compute_fingerprint(
        {
            "op": "ADJUSTMENT",
            "company_id": str(company_id),
            "warehouse_id": str(warehouse_id),
            "product_id": str(product_id),
            "adjustment_type": adjustment_type,
            "quantity": str(qty),
            "reason_code": reason_code,
            "remarks": remarks or "",
            "reversal_of_ledger_id": str(reversal_of_ledger_id) if reversal_of_ledger_id else "",
        }
    )

    if cleaned_key:
        replay = _find_idempotent_replay(
            db, company_id=company_id, idempotency_key=cleaned_key, fingerprint=fingerprint
        )
        if replay is not None:
            return replay

    _company, warehouse, product = _load_active_entities_for_write(
        db,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    _validate_discrete_quantity(qty, product.unit_of_measure)

    balance = _lock_balance_row(
        db, company_id=company_id, warehouse_id=warehouse_id, product_id=product_id
    )

    prev_on_hand = Decimal(balance.on_hand_qty).quantize(Q4)
    prev_reserved = Decimal(balance.reserved_qty).quantize(Q4)
    new_on_hand = (prev_on_hand + qty_delta).quantize(Q4)

    if new_on_hand < ZERO:
        raise InventoryConflictError(
            f"Insufficient stock. Current on-hand is {_fmt(prev_on_hand)}, cannot decrease by {_fmt(qty)}."
        )
    if new_on_hand < prev_reserved:
        available = (prev_on_hand - prev_reserved).quantize(Q4)
        raise InventoryConflictError(
            f"Insufficient available stock. Reserved is {_fmt(prev_reserved)} and available is {_fmt(available)}; cannot decrease by {_fmt(qty)}."
        )

    now = _utc_now()
    adj_number = _generate_adjustment_number("ADJ", txn_dt)
    adjustment = StockAdjustment(
        company_id=company_id,
        warehouse_id=warehouse_id,
        adjustment_number=adj_number,
        adjustment_type="ADJUSTMENT",
        status="POSTED",
        reason_code=reason_code,
        remarks=remarks,
        transaction_date=txn_dt,
        posted_at=now,
        created_by_id=actor.id,
        posted_by_id=actor.id,
        idempotency_key=cleaned_key,
        request_fingerprint=fingerprint if cleaned_key else None,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(adjustment)
        db.flush()

        db.add(
            StockAdjustmentLine(
                adjustment_id=adjustment.id,
                company_id=company_id,
                product_id=product_id,
                quantity_delta=qty_delta,
            )
        )

        balance.on_hand_qty = new_on_hand
        balance.updated_at = now
        db.add(balance)

        ledger_entry = StockLedgerEntry(
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            quantity_delta=qty_delta,
            previous_on_hand=prev_on_hand,
            new_on_hand=new_on_hand,
            previous_reserved=prev_reserved,
            new_reserved=prev_reserved,
            reference_type="ADJUSTMENT",
            reference_id=adjustment.id,
            idempotency_key=cleaned_key,
            reason_code=reason_code,
            remarks=remarks,
            transaction_date=txn_dt,
            created_by_id=actor.id,
            created_at=now,
            reversed_entry_id=reversal_of_ledger_id,
        )
        db.add(ledger_entry)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if cleaned_key:
            replay = _find_idempotent_replay(
                db, company_id=company_id, idempotency_key=cleaned_key, fingerprint=fingerprint
            )
            if replay is not None:
                return replay
        raise InventoryConflictError(
            "Stock adjustment conflict occurred. Please retry."
        ) from exc

    db.refresh(balance)
    db.refresh(ledger_entry)
    opening_recorded = (
        company_id,
        warehouse_id,
        product_id,
    ) in _has_opening_stock_map(db, [(company_id, warehouse_id, product_id)])
    return StockAdjustmentResultOut(
        balance=_build_balance_item_out(
            balance,
            product=product,
            warehouse=warehouse,
            opening_stock_recorded=opening_recorded,
        ),
        ledger_entry=_build_ledger_item_out(
            ledger_entry,
            product=product,
            warehouse=warehouse,
            user=actor,
            reference_label=adj_number,
            is_reversed=False,
        ),
        replayed=False,
    )


def reverse_stock_adjustment(
    db: Session,
    *,
    actor: User,
    company_id: uuid.UUID | None,
    ledger_id: uuid.UUID,
    reason_code: str,
    remarks: str | None,
    transaction_date: datetime | None,
    idempotency_key: str | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> StockAdjustmentResultOut:
    cleaned_key = _normalize_idempotency_key(idempotency_key)
    txn_dt = _validate_transaction_date(transaction_date or _utc_now())

    orig_stmt = select(StockLedgerEntry).where(StockLedgerEntry.id == ledger_id)
    if company_id is not None:
        orig_stmt = orig_stmt.where(StockLedgerEntry.company_id == company_id)
    original = db.execute(orig_stmt).scalar_one_or_none()
    if original is None:
        raise InventoryNotFoundError("Stock ledger entry not found.")

    _validate_warehouse_scope(
        warehouse_id=original.warehouse_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    if original.movement_type not in {"ADJUSTMENT_IN", "ADJUSTMENT_OUT"}:
        raise InventoryConflictError(
            "Only manual stock adjustments can be reversed through this endpoint."
        )

    fingerprint = _compute_fingerprint(
        {
            "op": "REVERSAL",
            "ledger_id": str(original.id),
            "reason_code": reason_code,
            "remarks": remarks or "",
        }
    )

    if cleaned_key:
        replay = _find_idempotent_replay(
            db,
            company_id=original.company_id,
            idempotency_key=cleaned_key,
            fingerprint=fingerprint,
        )
        if replay is not None:
            return replay

    _company, warehouse, product = _load_active_entities_for_write(
        db,
        company_id=original.company_id,
        warehouse_id=original.warehouse_id,
        product_id=original.product_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    balance = _lock_balance_row(
        db,
        company_id=original.company_id,
        warehouse_id=original.warehouse_id,
        product_id=original.product_id,
    )

    already_reversed = db.scalar(
        select(StockLedgerEntry.id).where(StockLedgerEntry.reversed_entry_id == original.id)
    )
    if already_reversed is not None:
        raise InventoryConflictError("This stock adjustment has already been reversed.")

    reversal_delta = (-Decimal(original.quantity_delta)).quantize(Q4)
    prev_on_hand = Decimal(balance.on_hand_qty).quantize(Q4)
    prev_reserved = Decimal(balance.reserved_qty).quantize(Q4)
    new_on_hand = (prev_on_hand + reversal_delta).quantize(Q4)

    if new_on_hand < ZERO or new_on_hand < prev_reserved:
        available = (prev_on_hand - prev_reserved).quantize(Q4)
        raise InventoryConflictError(
            f"Cannot reverse this adjustment because current available stock ({_fmt(available)}) is insufficient."
        )

    now = _utc_now()
    adj_number = _generate_adjustment_number("REV", txn_dt)
    orig_adj_id = original.reference_id if original.reference_type == "ADJUSTMENT" else None

    adjustment = StockAdjustment(
        company_id=original.company_id,
        warehouse_id=original.warehouse_id,
        adjustment_number=adj_number,
        adjustment_type="ADJUSTMENT",
        status="POSTED",
        reason_code=reason_code,
        remarks=remarks or f"Reversal of ledger entry {original.id}",
        transaction_date=txn_dt,
        posted_at=now,
        created_by_id=actor.id,
        posted_by_id=actor.id,
        idempotency_key=cleaned_key,
        request_fingerprint=fingerprint if cleaned_key else None,
        reversal_of_adjustment_id=orig_adj_id,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(adjustment)
        db.flush()

        db.add(
            StockAdjustmentLine(
                adjustment_id=adjustment.id,
                company_id=original.company_id,
                product_id=original.product_id,
                quantity_delta=reversal_delta,
            )
        )

        balance.on_hand_qty = new_on_hand
        balance.updated_at = now
        db.add(balance)

        ledger_entry = StockLedgerEntry(
            company_id=original.company_id,
            warehouse_id=original.warehouse_id,
            product_id=original.product_id,
            movement_type="ADJUSTMENT_REVERSAL",
            quantity_delta=reversal_delta,
            previous_on_hand=prev_on_hand,
            new_on_hand=new_on_hand,
            previous_reserved=prev_reserved,
            new_reserved=prev_reserved,
            reference_type="ADJUSTMENT_REVERSAL",
            reference_id=adjustment.id,
            idempotency_key=cleaned_key,
            reason_code=reason_code,
            remarks=remarks or f"Reversal of ledger entry {original.id}",
            transaction_date=txn_dt,
            created_by_id=actor.id,
            created_at=now,
            reversed_entry_id=original.id,
        )
        db.add(ledger_entry)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if cleaned_key:
            replay = _find_idempotent_replay(
                db,
                company_id=original.company_id,
                idempotency_key=cleaned_key,
                fingerprint=fingerprint,
            )
            if replay is not None:
                return replay
        raise InventoryConflictError("This stock adjustment has already been reversed.") from exc

    db.refresh(balance)
    db.refresh(ledger_entry)
    opening_recorded = (
        original.company_id,
        original.warehouse_id,
        original.product_id,
    ) in _has_opening_stock_map(
        db, [(original.company_id, original.warehouse_id, original.product_id)]
    )
    return StockAdjustmentResultOut(
        balance=_build_balance_item_out(
            balance,
            product=product,
            warehouse=warehouse,
            opening_stock_recorded=opening_recorded,
        ),
        ledger_entry=_build_ledger_item_out(
            ledger_entry,
            product=product,
            warehouse=warehouse,
            user=actor,
            reference_label=adj_number,
            is_reversed=False,
        ),
        replayed=False,
    )


def update_low_stock_threshold(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    low_stock_threshold: Decimal | None,
) -> InventoryBalanceItemOut:
    wh_stmt = select(Warehouse).where(Warehouse.id == warehouse_id)
    if company_id is not None:
        wh_stmt = wh_stmt.where(Warehouse.company_id == company_id)
    warehouse = db.execute(wh_stmt).scalar_one_or_none()
    if warehouse is None:
        raise InventoryNotFoundError("Warehouse not found.")

    prod_stmt = (
        select(Product)
        .options(joinedload(Product.category))
        .where(
            Product.id == product_id,
            Product.company_id == warehouse.company_id,
        )
    )
    product = db.execute(prod_stmt).scalar_one_or_none()
    if product is None:
        raise InventoryNotFoundError("Product not found.")

    company = db.scalar(select(Company).where(Company.id == warehouse.company_id))
    if company is None or not company.is_active:
        raise InventoryValidationError("Cannot update thresholds for a deactivated company.")

    balance = _lock_balance_row(
        db,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        product_id=product.id,
    )
    balance.low_stock_threshold = (low_stock_threshold or ZERO).quantize(Q4)
    balance.updated_at = _utc_now()
    db.add(balance)
    db.commit()
    db.refresh(balance)

    opening_recorded = (
        warehouse.company_id,
        warehouse.id,
        product.id,
    ) in _has_opening_stock_map(db, [(warehouse.company_id, warehouse.id, product.id)])
    return _build_balance_item_out(
        balance,
        product=product,
        warehouse=warehouse,
        opening_stock_recorded=opening_recorded,
    )


def get_inventory_summary(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> InventorySummaryOut:
    if warehouse_id is not None:
        _validate_warehouse_scope(
            warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
        )

    if allowed_warehouse_ids is not None and len(allowed_warehouse_ids) == 0:
        return InventorySummaryOut(
            total_products=0,
            stocked_sku_warehouse_pairs=0,
            low_stock_count=0,
            out_of_stock_count=0,
            active_warehouses=0,
            totals_by_uom=[],
            warehouse_summaries=[],
        )

    wh_stmt = select(Warehouse)
    if company_id is not None:
        wh_stmt = wh_stmt.where(Warehouse.company_id == company_id)
    if warehouse_id is not None:
        wh_stmt = wh_stmt.where(Warehouse.id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        wh_stmt = wh_stmt.where(Warehouse.id.in_(allowed_warehouse_ids))
    warehouses = list(db.scalars(wh_stmt.order_by(Warehouse.name.asc())).all())
    active_warehouses = sum(1 for w in warehouses if w.is_active)

    bal_stmt = select(InventoryBalance).options(
        joinedload(InventoryBalance.product),
        joinedload(InventoryBalance.warehouse),
    )
    if company_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.company_id == company_id)
    if warehouse_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id.in_(allowed_warehouse_ids))

    balances = list(db.scalars(bal_stmt).all())

    uom_totals: dict[str, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO, ZERO, ZERO])
    wh_buckets: dict[uuid.UUID, dict] = {
        w.id: {
            "warehouse": w,
            "sku_count": 0,
            "low_stock_count": 0,
            "out_of_stock_count": 0,
            "uom": defaultdict(lambda: [ZERO, ZERO, ZERO, ZERO]),
        }
        for w in warehouses
    }

    distinct_products: set[uuid.UUID] = set()
    low_stock_count = 0
    out_of_stock_count = 0

    for bal in balances:
        prod = bal.product
        on_hand = Decimal(bal.on_hand_qty).quantize(Q4)
        reserved = Decimal(bal.reserved_qty).quantize(Q4)
        incoming = Decimal(bal.incoming_qty).quantize(Q4)
        available = (on_hand - reserved).quantize(Q4)
        threshold = Decimal(bal.low_stock_threshold).quantize(Q4)
        status = _compute_stock_status(on_hand, available, threshold)

        distinct_products.add(bal.product_id)
        if status == "low_stock":
            low_stock_count += 1
        elif status == "out_of_stock":
            out_of_stock_count += 1

        uom = prod.unit_of_measure
        uom_totals[uom][0] += on_hand
        uom_totals[uom][1] += reserved
        uom_totals[uom][2] += available
        uom_totals[uom][3] += incoming

        bucket = wh_buckets.get(bal.warehouse_id)
        if bucket is not None:
            bucket["sku_count"] += 1
            if status == "low_stock":
                bucket["low_stock_count"] += 1
            elif status == "out_of_stock":
                bucket["out_of_stock_count"] += 1
            bucket["uom"][uom][0] += on_hand
            bucket["uom"][uom][1] += reserved
            bucket["uom"][uom][2] += available
            bucket["uom"][uom][3] += incoming

    def _serialize_uom_map(m: dict[str, list[Decimal]]) -> list[UomTotalOut]:
        return [
            UomTotalOut(
                unit_of_measure=uom,
                on_hand_qty=_fmt(vals[0]),
                reserved_qty=_fmt(vals[1]),
                available_qty=_fmt(vals[2]),
                incoming_qty=_fmt(vals[3]),
            )
            for uom, vals in sorted(m.items(), key=lambda kv: kv[0].lower())
        ]

    warehouse_summaries = [
        WarehouseStockSummaryOut(
            warehouse_id=w.id,
            warehouse_name=w.name,
            warehouse_code=w.code,
            is_active=w.is_active,
            sku_count=wh_buckets[w.id]["sku_count"],
            low_stock_count=wh_buckets[w.id]["low_stock_count"],
            out_of_stock_count=wh_buckets[w.id]["out_of_stock_count"],
            totals_by_uom=_serialize_uom_map(wh_buckets[w.id]["uom"]),
        )
        for w in warehouses
    ]

    return InventorySummaryOut(
        total_products=len(distinct_products),
        stocked_sku_warehouse_pairs=len(balances),
        low_stock_count=low_stock_count,
        out_of_stock_count=out_of_stock_count,
        active_warehouses=active_warehouses,
        totals_by_uom=_serialize_uom_map(uom_totals),
        warehouse_summaries=warehouse_summaries,
    )


def list_inventory_balances(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    stock_status: str | None = None,
    search: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[InventoryBalanceItemOut]:
    if warehouse_id is not None:
        _validate_warehouse_scope(
            warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
        )
    if allowed_warehouse_ids is not None and len(allowed_warehouse_ids) == 0:
        return PaginatedResponse(items=[], total=0, page=page, page_size=page_size)

    stmt = (
        select(InventoryBalance)
        .join(Product, Product.id == InventoryBalance.product_id)
        .join(Warehouse, Warehouse.id == InventoryBalance.warehouse_id)
        .outerjoin(Category, Category.id == Product.category_id)
        .options(
            joinedload(InventoryBalance.product).joinedload(Product.category),
            joinedload(InventoryBalance.warehouse),
        )
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(allowed_warehouse_ids))
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.barcode.ilike(pattern),
                Warehouse.name.ilike(pattern),
                Warehouse.code.ilike(pattern),
                Category.name.ilike(pattern),
            )
        )
    if stock_status == "out_of_stock":
        stmt = stmt.where(InventoryBalance.on_hand_qty <= ZERO)
    elif stock_status == "low_stock":
        stmt = stmt.where(
            InventoryBalance.on_hand_qty > ZERO,
            InventoryBalance.low_stock_threshold > ZERO,
            (InventoryBalance.on_hand_qty - InventoryBalance.reserved_qty)
            <= InventoryBalance.low_stock_threshold,
        )
    elif stock_status == "in_stock":
        stmt = stmt.where(
            InventoryBalance.on_hand_qty > ZERO,
            or_(
                InventoryBalance.low_stock_threshold <= ZERO,
                (InventoryBalance.on_hand_qty - InventoryBalance.reserved_qty)
                > InventoryBalance.low_stock_threshold,
            ),
        )

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Product.name.asc(), Warehouse.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    opening_set = _has_opening_stock_map(
        db, [(r.company_id, r.warehouse_id, r.product_id) for r in rows]
    )
    items = [
        _build_balance_item_out(
            r,
            product=r.product,
            warehouse=r.warehouse,
            opening_stock_recorded=(r.company_id, r.warehouse_id, r.product_id) in opening_set,
        )
        for r in rows
    ]
    return PaginatedResponse(items=items, total=int(total), page=page, page_size=page_size)


def get_product_inventory_view(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    product_id: uuid.UUID,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> ProductInventoryViewOut:
    prod_stmt = select(Product).options(joinedload(Product.category)).where(Product.id == product_id)
    if company_id is not None:
        prod_stmt = prod_stmt.where(Product.company_id == company_id)
    product = db.execute(prod_stmt).scalar_one_or_none()
    if product is None:
        raise InventoryNotFoundError("Product not found.")

    bal_stmt = (
        select(InventoryBalance)
        .options(
            joinedload(InventoryBalance.product).joinedload(Product.category),
            joinedload(InventoryBalance.warehouse),
        )
        .where(
            InventoryBalance.company_id == product.company_id,
            InventoryBalance.product_id == product.id,
        )
    )
    if allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return ProductInventoryViewOut(
                product=_product_ref(product),
                totals=UomTotalOut(
                    unit_of_measure=product.unit_of_measure,
                    on_hand_qty=_fmt(ZERO),
                    reserved_qty=_fmt(ZERO),
                    available_qty=_fmt(ZERO),
                    incoming_qty=_fmt(ZERO),
                ),
                items=[],
            )
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id.in_(allowed_warehouse_ids))

    rows = list(db.scalars(bal_stmt).all())
    opening_set = _has_opening_stock_map(
        db, [(r.company_id, r.warehouse_id, r.product_id) for r in rows]
    )
    total_oh = total_res = total_inc = ZERO
    items: list[InventoryBalanceItemOut] = []
    for r in rows:
        total_oh += Decimal(r.on_hand_qty).quantize(Q4)
        total_res += Decimal(r.reserved_qty).quantize(Q4)
        total_inc += Decimal(r.incoming_qty).quantize(Q4)
        items.append(
            _build_balance_item_out(
                r,
                product=product,
                warehouse=r.warehouse,
                opening_stock_recorded=(r.company_id, r.warehouse_id, r.product_id) in opening_set,
            )
        )
    return ProductInventoryViewOut(
        product=_product_ref(product),
        totals=UomTotalOut(
            unit_of_measure=product.unit_of_measure,
            on_hand_qty=_fmt(total_oh),
            reserved_qty=_fmt(total_res),
            available_qty=_fmt(total_oh - total_res),
            incoming_qty=_fmt(total_inc),
        ),
        items=items,
    )


def get_warehouse_inventory_view(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    stock_status: str | None = None,
    search: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    page: int = 1,
    page_size: int = 20,
) -> WarehouseInventoryViewOut:
    _validate_warehouse_scope(
        warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
    )
    wh_stmt = select(Warehouse).where(Warehouse.id == warehouse_id)
    if company_id is not None:
        wh_stmt = wh_stmt.where(Warehouse.company_id == company_id)
    warehouse = db.execute(wh_stmt).scalar_one_or_none()
    if warehouse is None:
        raise InventoryNotFoundError("Warehouse not found.")

    paginated = list_inventory_balances(
        db,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        product_id=product_id,
        category_id=category_id,
        stock_status=stock_status,
        search=search,
        allowed_warehouse_ids=allowed_warehouse_ids,
        page=page,
        page_size=page_size,
    )
    summary = get_inventory_summary(
        db,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    return WarehouseInventoryViewOut(
        warehouse=_warehouse_ref(warehouse),
        totals_by_uom=summary.totals_by_uom,
        items=paginated,
    )


def get_inventory_detail(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> InventoryDetailOut:
    _validate_warehouse_scope(
        warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
    )
    wh_stmt = select(Warehouse).where(Warehouse.id == warehouse_id)
    if company_id is not None:
        wh_stmt = wh_stmt.where(Warehouse.company_id == company_id)
    warehouse = db.execute(wh_stmt).scalar_one_or_none()
    if warehouse is None:
        raise InventoryNotFoundError("Warehouse not found.")

    product = db.scalar(
        select(Product)
        .options(joinedload(Product.category))
        .where(Product.id == product_id, Product.company_id == warehouse.company_id)
    )
    if product is None:
        raise InventoryNotFoundError("Product not found.")

    balance = db.scalar(
        select(InventoryBalance).where(
            InventoryBalance.company_id == warehouse.company_id,
            InventoryBalance.warehouse_id == warehouse.id,
            InventoryBalance.product_id == product.id,
        )
    )
    recent_rows = list(
        db.scalars(
            select(StockLedgerEntry)
            .options(joinedload(StockLedgerEntry.created_by))
            .where(
                StockLedgerEntry.company_id == warehouse.company_id,
                StockLedgerEntry.warehouse_id == warehouse.id,
                StockLedgerEntry.product_id == product.id,
            )
            .order_by(StockLedgerEntry.created_at.desc(), StockLedgerEntry.id.desc())
            .limit(10)
        ).all()
    )
    ref_ids = {r.reference_id for r in recent_rows if r.reference_id is not None}
    labels = _load_adjustment_labels(db, ref_ids)
    reversed_ids = _load_reversed_entry_ids(db, {r.id for r in recent_rows})
    opening_set = _has_opening_stock_map(
        db, [(warehouse.company_id, warehouse.id, product.id)]
    )

    if balance is None:
        base = InventoryBalanceItemOut(
            id=uuid.UUID(int=0),
            company_id=warehouse.company_id,
            warehouse_id=warehouse.id,
            product_id=product.id,
            product=_product_ref(product),
            warehouse=_warehouse_ref(warehouse),
            on_hand_qty=_fmt(ZERO),
            reserved_qty=_fmt(ZERO),
            available_qty=_fmt(ZERO),
            incoming_qty=_fmt(ZERO),
            low_stock_threshold=None,
            stock_status="out_of_stock",
            opening_stock_recorded=False,
            updated_at=_utc_now(),
        )
    else:
        base = _build_balance_item_out(
            balance,
            product=product,
            warehouse=warehouse,
            opening_stock_recorded=(warehouse.company_id, warehouse.id, product.id) in opening_set,
        )

    recent_movements = [
        _build_ledger_item_out(
            r,
            product=product,
            warehouse=warehouse,
            user=r.created_by,
            reference_label=labels.get(r.reference_id) if r.reference_id else None,
            is_reversed=r.id in reversed_ids,
        )
        for r in recent_rows
    ]
    return InventoryDetailOut(**base.model_dump(), recent_movements=recent_movements)


def list_stock_ledger(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    movement_type: str | None = None,
    reference_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    created_by: uuid.UUID | None = None,
    search: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[StockLedgerItemOut]:
    if warehouse_id is not None:
        _validate_warehouse_scope(
            warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
        )
    if allowed_warehouse_ids is not None and len(allowed_warehouse_ids) == 0:
        return PaginatedResponse(items=[], total=0, page=page, page_size=page_size)

    stmt = (
        select(StockLedgerEntry)
        .join(Product, Product.id == StockLedgerEntry.product_id)
        .join(Warehouse, Warehouse.id == StockLedgerEntry.warehouse_id)
        .options(
            joinedload(StockLedgerEntry.product).joinedload(Product.category),
            joinedload(StockLedgerEntry.warehouse),
            joinedload(StockLedgerEntry.created_by),
        )
    )
    if company_id is not None:
        stmt = stmt.where(StockLedgerEntry.company_id == company_id)
    if warehouse_id is not None:
        stmt = stmt.where(StockLedgerEntry.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        stmt = stmt.where(StockLedgerEntry.warehouse_id.in_(allowed_warehouse_ids))
    if product_id is not None:
        stmt = stmt.where(StockLedgerEntry.product_id == product_id)
    if movement_type and movement_type.strip() and movement_type != "all":
        db_mt = _map_movement_type_filter(movement_type.strip())
        stmt = stmt.where(StockLedgerEntry.movement_type == db_mt)
    if reference_type and reference_type.strip():
        stmt = stmt.where(StockLedgerEntry.reference_type == reference_type.strip())
    if created_by is not None:
        stmt = stmt.where(StockLedgerEntry.created_by_id == created_by)
    if date_from and date_from.strip():
        try:
            dt_from = datetime.fromisoformat(date_from.strip().replace("Z", "+00:00"))
            stmt = stmt.where(StockLedgerEntry.transaction_date >= _ensure_utc(dt_from))
        except ValueError:
            raise InventoryValidationError("Invalid date_from format.")
    if date_to and date_to.strip():
        raw_to = date_to.strip()
        try:
            dt_to = datetime.fromisoformat(raw_to.replace("Z", "+00:00"))
            if len(raw_to) == 10:  # YYYY-MM-DD inclusive end-of-day
                dt_to = dt_to.replace(hour=23, minute=59, second=59, microsecond=999999)
            stmt = stmt.where(StockLedgerEntry.transaction_date <= _ensure_utc(dt_to))
        except ValueError:
            raise InventoryValidationError("Invalid date_to format.")
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        matching_adj_ids = select(StockAdjustment.id).where(
            StockAdjustment.adjustment_number.ilike(pattern)
        )
        matching_grn_ids = select(GoodsReceipt.id).where(
            GoodsReceipt.receipt_number.ilike(pattern)
        )
        matching_gi_ids = select(GoodsIssue.id).where(
            GoodsIssue.issue_number.ilike(pattern)
        )
        matching_disp_ids = (
            select(StockTransferDispatch.id)
            .join(StockTransfer, StockTransfer.id == StockTransferDispatch.transfer_id)
            .where(
                or_(
                    StockTransfer.transfer_number.ilike(pattern),
                    StockTransferDispatch.dispatch_number.ilike(pattern),
                )
            )
        )
        matching_trec_ids = (
            select(StockTransferReceipt.id)
            .join(StockTransfer, StockTransfer.id == StockTransferReceipt.transfer_id)
            .where(
                or_(
                    StockTransfer.transfer_number.ilike(pattern),
                    StockTransferReceipt.receipt_number.ilike(pattern),
                )
            )
        )
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Warehouse.name.ilike(pattern),
                Warehouse.code.ilike(pattern),
                StockLedgerEntry.remarks.ilike(pattern),
                StockLedgerEntry.reason_code.ilike(pattern),
                StockLedgerEntry.reference_id.in_(matching_adj_ids),
                StockLedgerEntry.reference_id.in_(matching_grn_ids),
                StockLedgerEntry.reference_id.in_(matching_gi_ids),
                StockLedgerEntry.reference_id.in_(matching_disp_ids),
                StockLedgerEntry.reference_id.in_(matching_trec_ids),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(
                StockLedgerEntry.transaction_date.desc(),
                StockLedgerEntry.created_at.desc(),
                StockLedgerEntry.id.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    ref_ids = {r.reference_id for r in rows if r.reference_id is not None}
    labels = _load_adjustment_labels(db, ref_ids)
    reversed_ids = _load_reversed_entry_ids(db, {r.id for r in rows})
    items = [
        _build_ledger_item_out(
            r,
            product=r.product,
            warehouse=r.warehouse,
            user=r.created_by,
            reference_label=labels.get(r.reference_id) if r.reference_id else None,
            is_reversed=r.id in reversed_ids,
        )
        for r in rows
    ]
    return PaginatedResponse(items=items, total=int(total), page=page, page_size=page_size)


def get_inventory_reconciliation(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> InventoryReconciliationResultOut:
    if warehouse_id is not None:
        _validate_warehouse_scope(
            warehouse_id=warehouse_id, allowed_warehouse_ids=allowed_warehouse_ids
        )

    bal_stmt = select(InventoryBalance).options(
        joinedload(InventoryBalance.product),
        joinedload(InventoryBalance.warehouse),
    )
    if company_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.company_id == company_id)
    if warehouse_id is not None:
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        if not allowed_warehouse_ids:
            return InventoryReconciliationResultOut(
                checked_pairs=0, mismatched_count=0, items=[]
            )
        bal_stmt = bal_stmt.where(InventoryBalance.warehouse_id.in_(allowed_warehouse_ids))

    balances = list(db.scalars(bal_stmt).all())

    ledger_sum_stmt = select(
        StockLedgerEntry.company_id,
        StockLedgerEntry.warehouse_id,
        StockLedgerEntry.product_id,
        func.coalesce(func.sum(StockLedgerEntry.quantity_delta), 0),
    ).group_by(
        StockLedgerEntry.company_id,
        StockLedgerEntry.warehouse_id,
        StockLedgerEntry.product_id,
    )
    if company_id is not None:
        ledger_sum_stmt = ledger_sum_stmt.where(StockLedgerEntry.company_id == company_id)
    if warehouse_id is not None:
        ledger_sum_stmt = ledger_sum_stmt.where(StockLedgerEntry.warehouse_id == warehouse_id)
    elif allowed_warehouse_ids is not None:
        ledger_sum_stmt = ledger_sum_stmt.where(
            StockLedgerEntry.warehouse_id.in_(allowed_warehouse_ids)
        )

    ledger_sums: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], Decimal] = {
        (r[0], r[1], r[2]): Decimal(str(r[3])).quantize(Q4)
        for r in db.execute(ledger_sum_stmt).all()
    }

    items: list[InventoryReconciliationItemOut] = []
    mismatched_count = 0
    for bal in balances:
        key = (bal.company_id, bal.warehouse_id, bal.product_id)
        bal_oh = Decimal(bal.on_hand_qty).quantize(Q4)
        l_sum = ledger_sums.get(key, ZERO)
        diff = (bal_oh - l_sum).quantize(Q4)
        is_ok = diff == ZERO
        if not is_ok:
            mismatched_count += 1
        items.append(
            InventoryReconciliationItemOut(
                warehouse_id=bal.warehouse_id,
                product_id=bal.product_id,
                warehouse_code=bal.warehouse.code,
                product_sku=bal.product.sku,
                balance_on_hand=_fmt(bal_oh),
                ledger_sum=_fmt(l_sum),
                difference=_fmt(diff),
                is_reconciled=is_ok,
            )
        )

    return InventoryReconciliationResultOut(
        checked_pairs=len(items),
        mismatched_count=mismatched_count,
        items=items,
    )
