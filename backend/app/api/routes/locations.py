import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_adjuster_with_csrf,
    require_inventory_reader,
    require_master_data_admin_with_csrf,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import BinStockAllocation, Product, Warehouse, WarehouseBin, WarehouseZone
from app.services.auth_service import AuthenticatedSession

router = APIRouter(prefix="/locations", tags=["Warehouse Zones & Bins (G-21)"])


class ZoneCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = None


class ZoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    code: str
    name: str
    description: str | None
    is_active: bool


class BinCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    zone_id: uuid.UUID | None = None
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    bin_type: str = Field(default="STORAGE", max_length=30)
    max_capacity: Decimal | None = Field(default=None, ge=0)


class BinUpdateIn(BaseModel):
    name: str | None = None
    zone_id: uuid.UUID | None = None
    is_active: bool | None = None


class BinOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    zone_id: uuid.UUID | None
    code: str
    name: str
    bin_type: str
    max_capacity: Decimal | None
    is_active: bool


class BinStockAssignIn(BaseModel):
    bin_id: uuid.UUID
    product_id: uuid.UUID
    quantity: Decimal = Field(..., ge=0)


class BinStockRelocateIn(BaseModel):
    from_bin_id: uuid.UUID
    to_bin_id: uuid.UUID
    product_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)


class BinStockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    bin_id: uuid.UUID
    product_id: uuid.UUID
    quantity: Decimal


def _ensure_wh(allowed: list[uuid.UUID] | None, wh_id: uuid.UUID) -> None:
    if allowed is not None and wh_id not in allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")


@router.get("/zones", response_model=list[ZoneOut])
def list_zones(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    stmt = select(WarehouseZone)
    if scoped_co is not None:
        stmt = stmt.where(WarehouseZone.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(WarehouseZone.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh(allowed_wh, warehouse_id)
        stmt = stmt.where(WarehouseZone.warehouse_id == warehouse_id)
    return list(db.scalars(stmt.order_by(WarehouseZone.code.asc())).all())


@router.post("/zones", response_model=ZoneOut, status_code=status.HTTP_201_CREATED)
def create_zone(
    payload: ZoneCreateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    wh = db.execute(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.company_id == company_id)).scalar_one_or_none()
    if wh is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found in this company.")
    zone = WarehouseZone(
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(zone)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Zone code already exists in this warehouse.") from exc
    db.refresh(zone)
    return zone


@router.get("/bins", response_model=list[BinOut])
def list_bins(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    zone_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    stmt = select(WarehouseBin)
    if scoped_co is not None:
        stmt = stmt.where(WarehouseBin.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(WarehouseBin.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh(allowed_wh, warehouse_id)
        stmt = stmt.where(WarehouseBin.warehouse_id == warehouse_id)
    if zone_id is not None:
        stmt = stmt.where(WarehouseBin.zone_id == zone_id)
    return list(db.scalars(stmt.order_by(WarehouseBin.code.asc())).all())


@router.post("/bins", response_model=BinOut, status_code=status.HTTP_201_CREATED)
def create_bin(
    payload: BinCreateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    wh = db.execute(select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.company_id == company_id)).scalar_one_or_none()
    if wh is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found in this company.")
    if payload.zone_id is not None:
        z = db.execute(select(WarehouseZone).where(WarehouseZone.id == payload.zone_id, WarehouseZone.warehouse_id == payload.warehouse_id, WarehouseZone.company_id == company_id)).scalar_one_or_none()
        if z is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found in this warehouse.")
    wb = WarehouseBin(
        company_id=company_id,
        warehouse_id=payload.warehouse_id,
        zone_id=payload.zone_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        bin_type=payload.bin_type.strip().upper(),
        max_capacity=payload.max_capacity,
    )
    db.add(wb)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Bin code already exists in this warehouse.") from exc
    db.refresh(wb)
    return wb


@router.patch("/bins/{bin_id}", response_model=BinOut)
def update_bin(
    bin_id: uuid.UUID,
    payload: BinUpdateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(WarehouseBin).where(WarehouseBin.id == bin_id)
    if scoped_co is not None:
        stmt = stmt.where(WarehouseBin.company_id == scoped_co)
    wb = db.execute(stmt).scalar_one_or_none()
    if wb is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bin not found.")

    if payload.is_active is False:
        stock_sum = db.execute(
            select(func.coalesce(func.sum(BinStockAllocation.quantity), 0)).where(BinStockAllocation.bin_id == wb.id)
        ).scalar_one()
        if Decimal(stock_sum) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate bin that still contains stock. Relocate stock first.",
            )
        wb.is_active = False
    elif payload.is_active is True:
        wb.is_active = True

    if payload.name is not None:
        wb.name = payload.name.strip()
    if payload.zone_id is not None:
        wb.zone_id = payload.zone_id
    db.add(wb)
    db.commit()
    db.refresh(wb)
    return wb


@router.get("/stock", response_model=list[BinStockOut])
def list_bin_stock(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    bin_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)
    stmt = select(BinStockAllocation)
    if scoped_co is not None:
        stmt = stmt.where(BinStockAllocation.company_id == scoped_co)
    if allowed_wh is not None:
        stmt = stmt.where(BinStockAllocation.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    if warehouse_id is not None:
        _ensure_wh(allowed_wh, warehouse_id)
        stmt = stmt.where(BinStockAllocation.warehouse_id == warehouse_id)
    if bin_id is not None:
        stmt = stmt.where(BinStockAllocation.bin_id == bin_id)
    if product_id is not None:
        stmt = stmt.where(BinStockAllocation.product_id == product_id)
    return list(db.scalars(stmt).all())


@router.post("/stock/assign", response_model=BinStockOut)
def assign_bin_stock(
    payload: BinStockAssignIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    b_stmt = select(WarehouseBin).where(WarehouseBin.id == payload.bin_id)
    if scoped_co is not None:
        b_stmt = b_stmt.where(WarehouseBin.company_id == scoped_co)
    wb = db.execute(b_stmt).scalar_one_or_none()
    if wb is None or not wb.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active bin not found.")
    _ensure_wh(resolve_allowed_warehouse_ids(auth.user), wb.warehouse_id)

    prod = db.execute(select(Product).where(Product.id == payload.product_id, Product.company_id == wb.company_id)).scalar_one_or_none()
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found in this company.")

    alloc = db.execute(
        select(BinStockAllocation).where(BinStockAllocation.bin_id == wb.id, BinStockAllocation.product_id == prod.id)
    ).scalar_one_or_none()
    if alloc is None:
        alloc = BinStockAllocation(
            company_id=wb.company_id,
            warehouse_id=wb.warehouse_id,
            bin_id=wb.id,
            product_id=prod.id,
            quantity=payload.quantity,
        )
    else:
        alloc.quantity = payload.quantity
    db.add(alloc)
    db.commit()
    db.refresh(alloc)
    return alloc


@router.post("/stock/relocate")
def relocate_bin_stock(
    payload: BinStockRelocateIn,
    auth: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
):
    if payload.from_bin_id == payload.to_bin_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source and destination bins must differ.")
    scoped_co = resolve_list_company_id(auth.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth.user)

    src_stmt = select(WarehouseBin).where(WarehouseBin.id == payload.from_bin_id)
    dst_stmt = select(WarehouseBin).where(WarehouseBin.id == payload.to_bin_id)
    if scoped_co is not None:
        src_stmt = src_stmt.where(WarehouseBin.company_id == scoped_co)
        dst_stmt = dst_stmt.where(WarehouseBin.company_id == scoped_co)
    src = db.execute(src_stmt).scalar_one_or_none()
    dst = db.execute(dst_stmt).scalar_one_or_none()
    if src is None or dst is None or not dst.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source or active destination bin not found.")
    if src.company_id != dst.company_id or src.warehouse_id != dst.warehouse_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Relocation must stay within the same warehouse.")
    _ensure_wh(allowed_wh, src.warehouse_id)

    src_alloc = db.execute(
        select(BinStockAllocation).where(BinStockAllocation.bin_id == src.id, BinStockAllocation.product_id == payload.product_id)
    ).scalar_one_or_none()
    if src_alloc is None or Decimal(src_alloc.quantity) < Decimal(payload.quantity):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Insufficient quantity in source bin.")

    dst_alloc = db.execute(
        select(BinStockAllocation).where(BinStockAllocation.bin_id == dst.id, BinStockAllocation.product_id == payload.product_id)
    ).scalar_one_or_none()
    src_alloc.quantity = Decimal(src_alloc.quantity) - Decimal(payload.quantity)
    if dst_alloc is None:
        dst_alloc = BinStockAllocation(
            company_id=dst.company_id,
            warehouse_id=dst.warehouse_id,
            bin_id=dst.id,
            product_id=payload.product_id,
            quantity=payload.quantity,
        )
    else:
        dst_alloc.quantity = Decimal(dst_alloc.quantity) + Decimal(payload.quantity)
    db.add(src_alloc)
    db.add(dst_alloc)
    db.commit()
    return {
        "from_bin_id": str(src.id),
        "from_qty": f"{Decimal(src_alloc.quantity):.4f}",
        "to_bin_id": str(dst.id),
        "to_qty": f"{Decimal(dst_alloc.quantity):.4f}",
    }
