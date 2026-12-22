"""Phase 3B Final Integration — Atomic G-20 (Batch/Serial/Expiry) & G-21 (Bin) helpers.

All helpers run inside the caller's active DB transaction (never commit directly),
use pure Decimal arithmetic, preserve untracked/binless workflows, enforce company/
warehouse isolation, and never fabricate historical tracking data.
"""

import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    BinStockAllocation,
    InventoryBatch,
    InventorySerial,
    Product,
    WarehouseBin,
)

Q4 = Decimal("0.0001")
ZERO = Decimal("0.0000")


class TrackingIntegrationError(ValueError):
    """Raised when batch, serial, expiry, or bin validation fails inside a transaction."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def dump_serials_json(serial_numbers: list[str] | None) -> str | None:
    if not serial_numbers:
        return None
    cleaned = [s.strip().upper() for s in serial_numbers if s and s.strip()]
    return json.dumps(cleaned) if cleaned else None


def parse_serials_json(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip().upper() for x in parsed if str(x).strip()]
    except (ValueError, TypeError):
        pass
    return []


def dispatch_serials_in_transit(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_numbers: list[str],
) -> list[InventorySerial]:
    """Transition AVAILABLE serials at source warehouse to IN_TRANSIT during transfer dispatch."""
    dispatched: list[InventorySerial] = []
    seen: set[str] = set()
    for raw in serial_numbers:
        sn = raw.strip().upper()
        if not sn:
            continue
        if sn in seen:
            raise TrackingIntegrationError(f"Duplicate serial '{sn}' in transfer dispatch request.")
        seen.add(sn)
        row = db.execute(
            select(InventorySerial).where(
                InventorySerial.company_id == company_id,
                InventorySerial.warehouse_id == warehouse_id,
                InventorySerial.product_id == product_id,
                InventorySerial.serial_number == sn,
            )
        ).scalar_one_or_none()
        if row is None:
            raise TrackingIntegrationError(f"Serial '{sn}' not found in source warehouse.")
        if row.status != "AVAILABLE":
            raise TrackingIntegrationError(f"Serial '{sn}' is not available for transfer (status: {row.status}).")
        row.status = "IN_TRANSIT"
        row.updated_at = _utc_now()
        db.add(row)
        dispatched.append(row)
    db.flush()
    return dispatched


def receive_serials_from_transit(
    db: Session,
    *,
    company_id: uuid.UUID,
    destination_warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_numbers: list[str],
    batch_id: uuid.UUID | None = None,
) -> list[InventorySerial]:
    """Transition IN_TRANSIT serials to AVAILABLE at destination warehouse upon transfer receipt."""
    received: list[InventorySerial] = []
    seen: set[str] = set()
    for raw in serial_numbers:
        sn = raw.strip().upper()
        if not sn:
            continue
        if sn in seen:
            raise TrackingIntegrationError(f"Duplicate serial '{sn}' in transfer receipt request.")
        seen.add(sn)
        row = db.execute(
            select(InventorySerial).where(
                InventorySerial.company_id == company_id,
                InventorySerial.product_id == product_id,
                InventorySerial.serial_number == sn,
            )
        ).scalar_one_or_none()
        if row is None:
            raise TrackingIntegrationError(f"Serial '{sn}' not found.")
        if row.status != "IN_TRANSIT":
            raise TrackingIntegrationError(f"Serial '{sn}' is not in transit (status: {row.status}).")
        row.warehouse_id = destination_warehouse_id
        if batch_id is not None:
            row.batch_id = batch_id
        row.status = "AVAILABLE"
        row.updated_at = _utc_now()
        db.add(row)
        received.append(row)
    db.flush()
    return received


def return_serials_to_supplier(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_numbers: list[str],
) -> list[InventorySerial]:
    """Mark AVAILABLE serials at warehouse as RETURNED when posted on a Purchase Return."""
    returned: list[InventorySerial] = []
    seen: set[str] = set()
    for raw in serial_numbers:
        sn = raw.strip().upper()
        if not sn:
            continue
        if sn in seen:
            raise TrackingIntegrationError(f"Duplicate serial '{sn}' in purchase return request.")
        seen.add(sn)
        row = db.execute(
            select(InventorySerial).where(
                InventorySerial.company_id == company_id,
                InventorySerial.warehouse_id == warehouse_id,
                InventorySerial.product_id == product_id,
                InventorySerial.serial_number == sn,
            )
        ).scalar_one_or_none()
        if row is None:
            raise TrackingIntegrationError(f"Serial '{sn}' not found in warehouse.")
        if row.status != "AVAILABLE":
            raise TrackingIntegrationError(f"Serial '{sn}' is not available to return (status: {row.status}).")
        row.status = "RETURNED"
        row.updated_at = _utc_now()
        db.add(row)
        returned.append(row)
    db.flush()
    return returned


def receive_into_batch(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: Decimal,
    batch_number: str | None,
    manufacturing_date: date | None = None,
    expiry_date: date | None = None,
) -> InventoryBatch | None:
    """Increase or create a batch record on Goods Receipt / Transfer Receipt."""
    if not batch_number or not batch_number.strip():
        return None
    if manufacturing_date and expiry_date and expiry_date < manufacturing_date:
        raise TrackingIntegrationError("Expiry date cannot precede manufacturing date.")

    norm_num = batch_number.strip().upper()
    inc = Decimal(qty).quantize(Q4, rounding=ROUND_HALF_UP)
    if inc <= ZERO:
        return None

    batch = db.execute(
        select(InventoryBatch).where(
            InventoryBatch.company_id == company_id,
            InventoryBatch.warehouse_id == warehouse_id,
            InventoryBatch.product_id == product_id,
            InventoryBatch.batch_number == norm_num,
        )
    ).scalar_one_or_none()

    if batch is None:
        status = "EXPIRED" if (expiry_date and expiry_date < date.today()) else "ACTIVE"
        batch = InventoryBatch(
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            batch_number=norm_num,
            manufacturing_date=manufacturing_date,
            expiry_date=expiry_date,
            quantity_on_hand=inc,
            status=status,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        db.add(batch)
    else:
        batch.quantity_on_hand = (Decimal(batch.quantity_on_hand) + inc).quantize(Q4, rounding=ROUND_HALF_UP)
        if batch.status == "DEPLETED":
            batch.status = "EXPIRED" if (batch.expiry_date and batch.expiry_date < date.today()) else "ACTIVE"
        batch.updated_at = _utc_now()
        db.add(batch)

    db.flush()
    return batch


def receive_serials(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_numbers: list[str] | None,
    batch_id: uuid.UUID | None = None,
) -> list[InventorySerial]:
    """Register unique serial numbers on Goods Receipt."""
    if not serial_numbers:
        return []
    created: list[InventorySerial] = []
    seen: set[str] = set()
    for raw in serial_numbers:
        sn = raw.strip().upper()
        if not sn:
            continue
        if sn in seen:
            raise TrackingIntegrationError(f"Duplicate serial number '{sn}' in request.")
        seen.add(sn)
        exists = db.execute(
            select(InventorySerial.id).where(
                InventorySerial.company_id == company_id,
                InventorySerial.product_id == product_id,
                InventorySerial.serial_number == sn,
            )
        ).scalar_one_or_none()
        if exists is not None:
            raise TrackingIntegrationError(f"Serial number '{sn}' already exists for this product.")
        row = InventorySerial(
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            batch_id=batch_id,
            serial_number=sn,
            status="AVAILABLE",
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        db.add(row)
        created.append(row)
    db.flush()
    return created


def deduct_batches_fefo(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: Decimal,
    explicit_batch_number: str | None = None,
) -> list[tuple[InventoryBatch, Decimal]]:
    """Deduct stock from batches using explicit batch selection or FEFO (excluding expired/quarantined)."""
    needed = Decimal(qty).quantize(Q4, rounding=ROUND_HALF_UP)
    if needed <= ZERO:
        return []

    today = date.today()
    if explicit_batch_number and explicit_batch_number.strip():
        norm_num = explicit_batch_number.strip().upper()
        batch = db.execute(
            select(InventoryBatch).where(
                InventoryBatch.company_id == company_id,
                InventoryBatch.warehouse_id == warehouse_id,
                InventoryBatch.product_id == product_id,
                InventoryBatch.batch_number == norm_num,
            )
        ).scalar_one_or_none()
        if batch is None:
            raise TrackingIntegrationError(f"Batch '{norm_num}' not found in this warehouse.")
        if batch.status != "ACTIVE":
            raise TrackingIntegrationError(f"Batch '{norm_num}' cannot be issued (status: {batch.status}).")
        if batch.expiry_date and batch.expiry_date < today:
            raise TrackingIntegrationError(f"Batch '{norm_num}' is expired ({batch.expiry_date}).")
        if Decimal(batch.quantity_on_hand) < needed:
            raise TrackingIntegrationError(
                f"Insufficient quantity in batch '{norm_num}' ({batch.quantity_on_hand} < {needed})."
            )
        batch.quantity_on_hand = (Decimal(batch.quantity_on_hand) - needed).quantize(Q4, rounding=ROUND_HALF_UP)
        if batch.quantity_on_hand == ZERO:
            batch.status = "DEPLETED"
        batch.updated_at = _utc_now()
        db.add(batch)
        db.flush()
        return [(batch, needed)]

    # FEFO: earliest expiry first, excluding expired/quarantined/depleted batches
    candidates = list(
        db.scalars(
            select(InventoryBatch)
            .where(
                InventoryBatch.company_id == company_id,
                InventoryBatch.warehouse_id == warehouse_id,
                InventoryBatch.product_id == product_id,
                InventoryBatch.status == "ACTIVE",
                InventoryBatch.quantity_on_hand > ZERO,
                or_(InventoryBatch.expiry_date.is_(None), InventoryBatch.expiry_date >= today),
            )
            .order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.created_at.asc())
        ).all()
    )
    if not candidates:
        return []

    total_available = sum((Decimal(b.quantity_on_hand) for b in candidates), ZERO)
    if total_available < needed:
        raise TrackingIntegrationError(
            f"Insufficient active unexpired batch stock ({total_available} < {needed})."
        )

    taken: list[tuple[InventoryBatch, Decimal]] = []
    remaining = needed
    for b in candidates:
        if remaining <= ZERO:
            break
        take = min(Decimal(b.quantity_on_hand), remaining).quantize(Q4, rounding=ROUND_HALF_UP)
        b.quantity_on_hand = (Decimal(b.quantity_on_hand) - take).quantize(Q4, rounding=ROUND_HALF_UP)
        if b.quantity_on_hand == ZERO:
            b.status = "DEPLETED"
        b.updated_at = _utc_now()
        db.add(b)
        taken.append((b, take))
        remaining = (remaining - take).quantize(Q4, rounding=ROUND_HALF_UP)
    db.flush()
    return taken


def issue_serials(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_numbers: list[str],
) -> list[InventorySerial]:
    """Validate and mark serial numbers ISSUED on Goods Issue (blocks duplicates/already-issued)."""
    issued: list[InventorySerial] = []
    seen: set[str] = set()
    for raw in serial_numbers:
        sn = raw.strip().upper()
        if not sn:
            continue
        if sn in seen:
            raise TrackingIntegrationError(f"Duplicate serial '{sn}' in issue request.")
        seen.add(sn)
        row = db.execute(
            select(InventorySerial).where(
                InventorySerial.company_id == company_id,
                InventorySerial.warehouse_id == warehouse_id,
                InventorySerial.product_id == product_id,
                InventorySerial.serial_number == sn,
            )
        ).scalar_one_or_none()
        if row is None:
            raise TrackingIntegrationError(f"Serial '{sn}' not found in this warehouse.")
        if row.status != "AVAILABLE":
            raise TrackingIntegrationError(f"Serial '{sn}' is not available (status: {row.status}).")
        row.status = "ISSUED"
        row.updated_at = _utc_now()
        db.add(row)
        issued.append(row)
    db.flush()
    return issued


def transfer_batch_identity(
    db: Session,
    *,
    company_id: uuid.UUID,
    source_warehouse_id: uuid.UUID,
    destination_warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    batch_number: str,
    qty: Decimal,
) -> tuple[InventoryBatch, InventoryBatch]:
    """Atomically move batch quantity from source warehouse to destination preserving expiry & identity."""
    taken = deduct_batches_fefo(
        db,
        company_id=company_id,
        warehouse_id=source_warehouse_id,
        product_id=product_id,
        qty=qty,
        explicit_batch_number=batch_number,
    )
    src_batch, moved_qty = taken[0]
    dst_batch = receive_into_batch(
        db,
        company_id=company_id,
        warehouse_id=destination_warehouse_id,
        product_id=product_id,
        qty=moved_qty,
        batch_number=src_batch.batch_number,
        manufacturing_date=src_batch.manufacturing_date,
        expiry_date=src_batch.expiry_date,
    )
    assert dst_batch is not None
    return src_batch, dst_batch


def restore_serial_on_return(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    serial_number: str,
    damaged: bool = False,
) -> InventorySerial:
    """Restore a returned serial to AVAILABLE (sellable) or DAMAGED status."""
    sn = serial_number.strip().upper()
    row = db.execute(
        select(InventorySerial).where(
            InventorySerial.company_id == company_id,
            InventorySerial.product_id == product_id,
            InventorySerial.serial_number == sn,
        )
    ).scalar_one_or_none()
    if row is None:
        raise TrackingIntegrationError(f"Serial '{sn}' not found for return.")
    row.warehouse_id = warehouse_id
    row.status = "DAMAGED" if damaged else "AVAILABLE"
    row.updated_at = _utc_now()
    db.add(row)
    db.flush()
    return row


def allocate_to_bin(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    bin_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: Decimal,
) -> BinStockAllocation:
    """Add received/transferred quantity into an active same-company, same-warehouse bin."""
    wb = db.execute(
        select(WarehouseBin).where(
            WarehouseBin.id == bin_id,
            WarehouseBin.company_id == company_id,
            WarehouseBin.warehouse_id == warehouse_id,
            WarehouseBin.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if wb is None:
        raise TrackingIntegrationError("Active destination bin not found in this warehouse.")

    inc = Decimal(qty).quantize(Q4, rounding=ROUND_HALF_UP)
    alloc = db.execute(
        select(BinStockAllocation).where(
            BinStockAllocation.company_id == company_id,
            BinStockAllocation.bin_id == wb.id,
            BinStockAllocation.product_id == product_id,
        )
    ).scalar_one_or_none()
    if alloc is None:
        alloc = BinStockAllocation(
            company_id=company_id,
            warehouse_id=warehouse_id,
            bin_id=wb.id,
            product_id=product_id,
            quantity=inc,
            updated_at=_utc_now(),
        )
    else:
        alloc.quantity = (Decimal(alloc.quantity) + inc).quantize(Q4, rounding=ROUND_HALF_UP)
        alloc.updated_at = _utc_now()
    db.add(alloc)
    db.flush()
    return alloc


def deduct_from_bin(
    db: Session,
    *,
    company_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    bin_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: Decimal,
) -> BinStockAllocation:
    """Deduct issued/transferred quantity from a same-company, same-warehouse bin (blocks negative)."""
    wb = db.execute(
        select(WarehouseBin).where(
            WarehouseBin.id == bin_id,
            WarehouseBin.company_id == company_id,
            WarehouseBin.warehouse_id == warehouse_id,
        )
    ).scalar_one_or_none()
    if wb is None:
        raise TrackingIntegrationError("Source bin not found in this warehouse.")

    dec = Decimal(qty).quantize(Q4, rounding=ROUND_HALF_UP)
    alloc = db.execute(
        select(BinStockAllocation).where(
            BinStockAllocation.company_id == company_id,
            BinStockAllocation.bin_id == wb.id,
            BinStockAllocation.product_id == product_id,
        )
    ).scalar_one_or_none()
    if alloc is None or Decimal(alloc.quantity) < dec:
        avail = Decimal(alloc.quantity) if alloc else ZERO
        raise TrackingIntegrationError(
            f"Insufficient stock in bin '{wb.code}' ({avail} < {dec})."
        )
    alloc.quantity = (Decimal(alloc.quantity) - dec).quantize(Q4, rounding=ROUND_HALF_UP)
    alloc.updated_at = _utc_now()
    db.add(alloc)
    db.flush()
    return alloc
