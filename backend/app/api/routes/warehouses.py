import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin_with_csrf,
    require_master_data_reader,
    resolve_create_company_id,
    resolve_list_company_id,
    resolve_target_company_id,
)
from app.db.session import get_db
from app.models import UserRole
from app.schemas.warehouses import (
    CreateWarehouseRequest,
    UpdateWarehouseRequest,
    UpdateWarehouseStatusRequest,
    WarehouseOut,
)
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.warehouse_service import (
    WarehouseNotFoundError,
    create_company_warehouse,
    get_warehouse_for_actor,
    list_company_warehouses,
    set_warehouse_active_status,
    update_company_warehouse,
)

router = APIRouter(prefix="/warehouses", tags=["Warehouse Management"])


def _allowed_warehouse_ids_for_read(auth_session: AuthenticatedSession) -> list[uuid.UUID] | None:
    if auth_session.user.role in {
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }:
        return auth_session.user.assigned_warehouse_ids
    return None


@router.get("", response_model=list[WarehouseOut])
def list_warehouses(
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> list[WarehouseOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh_ids = _allowed_warehouse_ids_for_read(auth_session)
    warehouses = list_company_warehouses(
        db, scoped_company_id, warehouse_ids=allowed_wh_ids
    )
    return [WarehouseOut.model_validate(w) for w in warehouses]


@router.get("/paginated")
def list_warehouses_paginated(
    search: str | None = Query(default=None, max_length=200),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
):
    from app.schemas.pagination import PaginatedResult
    from app.services.warehouse_service import list_company_warehouses_paginated

    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh_ids = _allowed_warehouse_ids_for_read(auth_session)
    rows, total, total_pages = list_company_warehouses_paginated(
        db,
        scoped_company_id,
        warehouse_ids=allowed_wh_ids,
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[WarehouseOut](
        items=[WarehouseOut.model_validate(w) for w in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{warehouse_id}", response_model=WarehouseOut)
def get_warehouse(
    warehouse_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    scoped_company_id = resolve_target_company_id(auth_session.user)
    allowed_wh_ids = _allowed_warehouse_ids_for_read(auth_session)
    try:
        warehouse = get_warehouse_for_actor(
            db,
            company_id=scoped_company_id,
            warehouse_id=warehouse_id,
            warehouse_ids=allowed_wh_ids,
        )
    except WarehouseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return WarehouseOut.model_validate(warehouse)


@router.post("", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: CreateWarehouseRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        warehouse = create_company_warehouse(
            db,
            company_id=target_company_id,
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

    record_audit_event_safe(
        db,
        action="warehouse.created",
        entity_type="warehouse",
        entity_id=warehouse.id,
        entity_label=warehouse.name,
        actor=auth_session.user,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        changes={"code": warehouse.code, "name": warehouse.name, "is_active": warehouse.is_active},
    )
    return WarehouseOut.model_validate(warehouse)


@router.put("/{warehouse_id}", response_model=WarehouseOut)
def update_warehouse(
    warehouse_id: uuid.UUID,
    payload: UpdateWarehouseRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    try:
        warehouse = update_company_warehouse(
            db,
            company_id=resolve_target_company_id(auth_session.user),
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

    record_audit_event_safe(
        db,
        action="warehouse.updated",
        entity_type="warehouse",
        entity_id=warehouse.id,
        entity_label=warehouse.name,
        actor=auth_session.user,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        changes={"code": warehouse.code, "name": warehouse.name, "is_active": warehouse.is_active},
    )
    return WarehouseOut.model_validate(warehouse)


@router.patch("/{warehouse_id}/status", response_model=WarehouseOut)
def update_warehouse_status(
    warehouse_id: uuid.UUID,
    payload: UpdateWarehouseStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> WarehouseOut:
    try:
        warehouse = set_warehouse_active_status(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            warehouse_id=warehouse_id,
            is_active=payload.is_active,
        )
    except WarehouseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    record_audit_event_safe(
        db,
        action="warehouse.status_changed",
        entity_type="warehouse",
        entity_id=warehouse.id,
        entity_label=warehouse.name,
        actor=auth_session.user,
        company_id=warehouse.company_id,
        warehouse_id=warehouse.id,
        changes={"is_active": warehouse.is_active},
    )
    return WarehouseOut.model_validate(warehouse)
