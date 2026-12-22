import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin_with_csrf,
    require_supplier_reader,
    resolve_create_company_id,
    resolve_list_company_id,
    resolve_target_company_id,
)
from app.db.session import get_db
from app.schemas.suppliers import (
    CreateSupplierRequest,
    SupplierOut,
    UpdateSupplierRequest,
    UpdateSupplierStatusRequest,
)
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.supplier_service import (
    SupplierNotFoundError,
    create_company_supplier,
    list_company_suppliers,
    set_supplier_active_status,
    update_company_supplier,
)

router = APIRouter(prefix="/suppliers", tags=["Supplier Management"])


@router.get("", response_model=list[SupplierOut])
def list_suppliers(
    search: str | None = Query(default=None, max_length=200),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
) -> list[SupplierOut]:
    suppliers = list_company_suppliers(
        db,
        resolve_list_company_id(auth_session.user, company_id),
        search=search,
        is_active=is_active,
    )
    return [SupplierOut.model_validate(s) for s in suppliers]


@router.get("/paginated")
def list_suppliers_paginated(
    search: str | None = Query(default=None, max_length=200),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
):
    from app.schemas.pagination import PaginatedResult
    from app.services.supplier_service import list_company_suppliers_paginated

    rows, total, total_pages = list_company_suppliers_paginated(
        db,
        resolve_list_company_id(auth_session.user, company_id),
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[SupplierOut](
        items=[SupplierOut.model_validate(s) for s in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{supplier_id}", response_model=SupplierOut)
def get_supplier(
    supplier_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
) -> SupplierOut:
    from app.services.supplier_service import _get_company_supplier

    try:
        supplier = _get_company_supplier(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            supplier_id=supplier_id,
        )
    except SupplierNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return SupplierOut.model_validate(supplier)


@router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: CreateSupplierRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        supplier = create_company_supplier(
            db,
            company_id=target_company_id,
            code=payload.code,
            name=payload.name,
            contact_person=payload.contact_person,
            email=str(payload.email) if payload.email else None,
            phone=payload.phone,
            alternate_phone=payload.alternate_phone,
            address=payload.address,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
            country=payload.country,
            tax_id=payload.tax_id,
            website=payload.website,
            notes=payload.notes,
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return SupplierOut.model_validate(supplier)


@router.put("/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: uuid.UUID,
    payload: UpdateSupplierRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierOut:
    try:
        supplier = update_company_supplier(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            supplier_id=supplier_id,
            code=payload.code,
            name=payload.name,
            contact_person=payload.contact_person,
            email=str(payload.email) if payload.email else None,
            phone=payload.phone,
            alternate_phone=payload.alternate_phone,
            address=payload.address,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
            country=payload.country,
            tax_id=payload.tax_id,
            website=payload.website,
            notes=payload.notes,
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except SupplierNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return SupplierOut.model_validate(supplier)


@router.patch("/{supplier_id}/status", response_model=SupplierOut)
def update_supplier_status(
    supplier_id: uuid.UUID,
    payload: UpdateSupplierStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierOut:
    try:
        supplier = set_supplier_active_status(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            supplier_id=supplier_id,
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except SupplierNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return SupplierOut.model_validate(supplier)
