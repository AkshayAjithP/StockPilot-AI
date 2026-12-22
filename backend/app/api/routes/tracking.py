import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_adjuster_with_csrf,
    require_inventory_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import InventoryBatch, InventorySerial, Product, Warehouse
from app.services.auth_service import AuthenticatedSession

router = APIRouter(prefix="/tracking", tags=["Batch/Serial/Expiry Tracking (G-20)"])


class BatchCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_number: str = Field(..., min_length=1, max_length=80)
    manufacturing_date: date | None = None
    expiry_date: date | None = None
    quantity_on_hand: Decimal = Field(default=Decimal("0.0000"), ge=0)
    notes: str | None = None


class BatchAdjustIn(BaseModel):
    quantity_delta: Decimal


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_number: str
    manufacturing_date: date | None
    expiry_date: date | None
    quantity_on_hand: Decimal
    status: str
    notes: str | None


class SerialCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    serial_number: str = Field(..., min_length=1, max_length=120)
    notes: str | None = None


class SerialStatusIn(BaseModel):
    status: str = Field(..., pattern="^(AVAILABLE|RESERVED|IN_TRANSIT|ISSUED|RETURNED|DAMAGED)$")
    warehouse_id: uuid.UUID | None = None


class SerialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    serial_number: str
    status: str
    notes: str | None


def _ensure_wh_access(allowed: list[uuid.UUID] | None, wh_id: uuid.UUID) -> None:
    if allowed is not None and wh_id not in allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    stmt = select(InventoryBatch)
    if scoped_co is not None:
        stmt = stmt.where(InventoryBatch.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(InventoryBatch.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh_access(allowed_wh, warehouse_id)
        stmt = stmt.where(InventoryBatch.warehouse_id == warehouse_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBatch.product_id == product_id)
    return list(db.scalars(stmt.order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.batch_number.asc())).all())


@router.get("/batches/fefo")
def fefo_allocation(
    warehouse_id: uuid.UUID = Query(...),
    product_id: uuid.UUID = Query(...),
    required_qty: Decimal = Query(..., gt=0),
    company_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    """Recommend First-Expired-First-Out (FEFO) batch allocations excluding expired/quarantined batches."""
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    _ensure_wh_access(allowed_wh, warehouse_id)
    today = date.today()
    stmt = select(InventoryBatch).where(
        InventoryBatch.warehouse_id == warehouse_id,
        InventoryBatch.product_id == product_id,
        InventoryBatch.status == "ACTIVE",
        InventoryBatch.quantity_on_hand > 0,
        or_(InventoryBatch.expiry_date.is_(None), InventoryBatch.expiry_date >= today),
    )
    if scoped_co is not None:
        stmt = stmt.where(InventoryBatch.company_id == scoped_co)
    batches = list(db.scalars(stmt.order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.created_at.asc())).all())

    remaining = Decimal(required_qty)
    allocations = []
    for b in batches:
        if remaining <= 0:
            break
        take = min(Decimal(b.quantity_on_hand), remaining)
        allocations.append({
            "batch_id": str(b.id),
            "batch_number": b.batch_number,
            "expiry_date": str(b.expiry_date) if b.expiry_date else None,
            "allocated_qty": f"{take:.4f}",
        })
        remaining -= take

    return {
        "required_qty": f"{Decimal(required_qty):.4f}",
        "allocated_qty": f"{(Decimal(required_qty) - remaining):.4f}",
        "shortfall_qty": f"{max(Decimal('0'), remaining):.4f}",
        "allocations": allocations,
    }


@router.get("/batches/expiry-alerts")
def expiry_alerts(
    days: int = Query(default=30, ge=1, le=365),
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    today = date.today()
    cutoff = today + timedelta(days=days)
    stmt = select(InventoryBatch).where(
        InventoryBatch.expiry_date.is_not(None),
        InventoryBatch.expiry_date <= cutoff,
        InventoryBatch.quantity_on_hand > 0,
    )
    if scoped_co is not None:
        stmt = stmt.where(InventoryBatch.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(InventoryBatch.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh_access(allowed_wh, warehouse_id)
        stmt = stmt.where(InventoryBatch.warehouse_id == warehouse_id)
    rows = list(db.scalars(stmt.order_by(InventoryBatch.expiry_date.asc())).all())
    expired = [BatchOut.model_validate(r) for r in rows if r.expiry_date and r.expiry_date < today]
    expiring_soon = [BatchOut.model_validate(r) for r in rows if r.expiry_date and today <= r.expiry_date <= cutoff]
    return {"days": days, "expired": expired, "expiring_soon": expiring_soon}


@router.post("/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreateIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    _ensure_wh_access(resolve_allowed_warehouse_ids(auth.user), payload.warehouse_id)

    wh = db.execute(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.company_id == company_id)).scalar_one_or_none()
    prod = db.execute(select(Product).where(Product.id == payload.product_id, Product.company_id == company_id)).scalar_one_or_none()
    if wh is None or prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse or product not found in this company.")

    if payload.manufacturing_date and payload.expiry_date and payload.expiry_date < payload.manufacturing_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expiry date cannot precede manufacturing date.")

    batch_status = "EXPIRED" if (payload.expiry_date and payload.expiry_date < date.today()) else "ACTIVE"
    batch = InventoryBatch(
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        product_id=payload.product_id,
        batch_number=payload.batch_number.strip().upper(),
        manufacturing_date=payload.manufacturing_date,
        expiry_date=payload.expiry_date,
        quantity_on_hand=payload.quantity_on_hand,
        status=batch_status,
        notes=payload.notes,
    )
    db.add(batch)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Batch number already exists for this warehouse and product.") from exc
    db.refresh(batch)
    return batch


@router.patch("/batches/{batch_id}/adjust", response_model=BatchOut)
def adjust_batch_qty(
    batch_id: uuid.UUID,
    payload: BatchAdjustIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(InventoryBatch).where(InventoryBatch.id == batch_id)
    if scoped_co is not None:
        stmt = stmt.where(InventoryBatch.company_id == scoped_co)
    batch = db.execute(stmt).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found.")
    _ensure_wh_access(resolve_allowed_warehouse_ids(auth.user), batch.warehouse_id)

    new_qty = Decimal(batch.quantity_on_hand) + Decimal(payload.quantity_delta)
    if new_qty < 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Batch quantity cannot become negative.")
    batch.quantity_on_hand = new_qty
    if new_qty == 0 and batch.status == "ACTIVE":
        batch.status = "DEPLETED"
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


@router.get("/serials", response_model=list[SerialOut])
def list_serials(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    stmt = select(InventorySerial)
    if scoped_co is not None:
        stmt = stmt.where(InventorySerial.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(InventorySerial.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh_access(allowed_wh, warehouse_id)
        stmt = stmt.where(InventorySerial.warehouse_id == warehouse_id)
    if product_id is not None:
        stmt = stmt.where(InventorySerial.product_id == product_id)
    if search and search.strip():
        stmt = stmt.where(InventorySerial.serial_number.ilike(f"%{search.strip()}%"))
    return list(db.scalars(stmt.order_by(InventorySerial.serial_number.asc())).all())


@router.post("/serials", response_model=SerialOut, status_code=status.HTTP_201_CREATED)
def create_serial(
    payload: SerialCreateIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    _ensure_wh_access(resolve_allowed_warehouse_ids(auth.user), payload.warehouse_id)

    wh = db.execute(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.company_id == company_id)).scalar_one_or_none()
    prod = db.execute(select(Product).where(Product.id == payload.product_id, Product.company_id == company_id)).scalar_one_or_none()
    if wh is None or prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse or product not found in this company.")

    serial = InventorySerial(
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        product_id=payload.product_id,
        batch_id=payload.batch_id,
        serial_number=payload.serial_number.strip().upper(),
        status="AVAILABLE",
        notes=payload.notes,
    )
    db.add(serial)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Serial number already exists for this product.") from exc
    db.refresh(serial)
    return serial


@router.patch("/serials/{serial_id}/status", response_model=SerialOut)
def update_serial_status(
    serial_id: uuid.UUID,
    payload: SerialStatusIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(InventorySerial).where(InventorySerial.id == serial_id)
    if scoped_co is not None:
        stmt = stmt.where(InventorySerial.company_id == scoped_co)
    serial = db.execute(stmt).scalar_one_or_none()
    if serial is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Serial number not found.")
    _ensure_wh_access(resolve_allowed_warehouse_ids(auth.user), serial.warehouse_id)
    if payload.warehouse_id is not None:
        _ensure_wh_access(resolve_allowed_warehouse_ids(auth.user), payload.warehouse_id)
        serial.warehouse_id = payload.warehouse_id
    serial.status = payload.status
    db.add(serial)
    db.commit()
    db.refresh(serial)
    return serial
