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
from app.schemas.supplier_products import (
    PaginatedSupplierProductsOut,
    SupplierProductCreateIn,
    SupplierProductOut,
    SupplierProductStatusIn,
    SupplierProductUpdateIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.supplier_product_service import (
    SupplierProductError,
    create_supplier_product,
    get_supplier_product_by_id,
    list_supplier_products,
    lookup_supplier_product,
    set_preferred_supplier_product,
    set_supplier_product_status,
    update_supplier_product,
)

router = APIRouter(prefix="/supplier-products", tags=["Supplier-Product Catalogue"])


@router.get("", response_model=PaginatedSupplierProductsOut)
def list_supplier_products_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    is_preferred: bool | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
) -> PaginatedSupplierProductsOut:
    return list_supplier_products(
        db,
        company_id=resolve_list_company_id(auth_session.user, company_id),
        supplier_id=supplier_id,
        product_id=product_id,
        is_preferred=is_preferred,
        is_active=is_active,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/lookup", response_model=SupplierProductOut | None)
def lookup_supplier_product_endpoint(
    supplier_id: uuid.UUID = Query(...),
    product_id: uuid.UUID = Query(...),
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
) -> SupplierProductOut | None:
    return lookup_supplier_product(
        db,
        company_id=resolve_list_company_id(auth_session.user, company_id),
        supplier_id=supplier_id,
        product_id=product_id,
    )


@router.get("/{item_id}", response_model=SupplierProductOut)
def get_supplier_product_endpoint(
    item_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_supplier_reader),
    db: Session = Depends(get_db),
) -> SupplierProductOut:
    try:
        return get_supplier_product_by_id(
            db,
            item_id=item_id,
            company_id=resolve_target_company_id(auth_session.user),
        )
    except SupplierProductError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=SupplierProductOut, status_code=status.HTTP_201_CREATED)
def create_supplier_product_endpoint(
    payload: SupplierProductCreateIn,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierProductOut:
    try:
        target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
        return create_supplier_product(
            db,
            company_id=target_company_id,
            payload=payload,
            actor=auth_session.user,
        )
    except SupplierProductError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.put("/{item_id}", response_model=SupplierProductOut)
def update_supplier_product_endpoint(
    item_id: uuid.UUID,
    payload: SupplierProductUpdateIn,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierProductOut:
    try:
        return update_supplier_product(
            db,
            item_id=item_id,
            company_id=resolve_target_company_id(auth_session.user),
            payload=payload,
            actor=auth_session.user,
        )
    except SupplierProductError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{item_id}/preferred", response_model=SupplierProductOut)
def set_preferred_endpoint(
    item_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierProductOut:
    try:
        return set_preferred_supplier_product(
            db,
            item_id=item_id,
            company_id=resolve_target_company_id(auth_session.user),
            actor=auth_session.user,
        )
    except SupplierProductError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.patch("/{item_id}/status", response_model=SupplierProductOut)
def set_status_endpoint(
    item_id: uuid.UUID,
    payload: SupplierProductStatusIn,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SupplierProductOut:
    try:
        return set_supplier_product_status(
            db,
            item_id=item_id,
            company_id=resolve_target_company_id(auth_session.user),
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except SupplierProductError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
