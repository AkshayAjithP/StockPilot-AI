import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_superadmin, require_superadmin_with_csrf
from app.db.session import get_db
from app.schemas.warehouses import (
    CreateWarehouseRequest,
    UpdateWarehouseRequest,
    UpdateWarehouseStatusRequest,
    WarehouseOut,
)
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.warehouse_service import (
    WarehouseNotFoundError,
    create_company_warehouse,
    list_company_warehouses,
    set_warehouse_active_status,
    update_company_warehouse,
)

router = APIRouter(prefix="/warehouses", tags=["Warehouse Management"])


@router.get("", response_model=list[WarehouseOut])
def list_warehouses(
    auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> list[WarehouseOut]:
    warehouses = list_company_warehouses(db, auth_session.user.company_id)
    return [WarehouseOut.model_validate(w) for w in warehouses]


@router.post("", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: CreateWarehouseRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    try:
        warehouse = create_company_warehouse(
            db,
            company_id=auth_session.user.company_id,
            name=payload.name,
            code=payload.code,
            address=payload.address,
            description=payload.description,
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return WarehouseOut.model_validate(warehouse)


@router.put("/{warehouse_id}", response_model=WarehouseOut)
def update_warehouse(
    warehouse_id: uuid.UUID,
    payload: UpdateWarehouseRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    try:
        warehouse = update_company_warehouse(
            db,
            company_id=auth_session.user.company_id,
            warehouse_id=warehouse_id,
            name=payload.name,
            code=payload.code,
            address=payload.address,
            description=payload.description,
        )
    except WarehouseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return WarehouseOut.model_validate(warehouse)


@router.patch("/{warehouse_id}/status", response_model=WarehouseOut)
def update_warehouse_status(
    warehouse_id: uuid.UUID,
    payload: UpdateWarehouseStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    try:
        warehouse = set_warehouse_active_status(
            db,
            company_id=auth_session.user.company_id,
            warehouse_id=warehouse_id,
            is_active=payload.is_active,
        )
    except WarehouseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return WarehouseOut.model_validate(warehouse)
