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
from app.schemas.products import (
    CreateProductRequest,
    GenerateSkuRequest,
    GenerateSkuResponse,
    ProductOut,
    UpdateProductRequest,
    UpdateProductStatusRequest,
)
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.product_service import (
    InvalidCategoryError,
    ProductNotFoundError,
    create_company_product,
    generate_unique_sku,
    list_company_products,
    set_product_active_status,
    update_company_product,
)

router = APIRouter(prefix="/products", tags=["Product Management"])


@router.get("", response_model=list[ProductOut])
def list_products(
    search: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    products = list_company_products(
        db,
        resolve_list_company_id(auth_session.user, company_id),
        search=search,
        category_id=category_id,
        is_active=is_active,
    )
    return [ProductOut.model_validate(p) for p in products]


@router.get("/paginated")
def list_products_paginated(
    search: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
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
    from app.services.product_service import list_company_products_paginated

    rows, total, total_pages = list_company_products_paginated(
        db,
        resolve_list_company_id(auth_session.user, company_id),
        search=search,
        category_id=category_id,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[ProductOut](
        items=[ProductOut.model_validate(p) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> ProductOut:
    from app.services.product_service import _get_company_product

    try:
        product = _get_company_product(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            product_id=product_id,
        )
    except ProductNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return ProductOut.model_validate(product)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: CreateProductRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> ProductOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        product = create_company_product(
            db,
            company_id=target_company_id,
            name=payload.name,
            sku=payload.sku,
            category_id=payload.category_id,
            description=payload.description,
            unit_of_measure=payload.unit_of_measure,
            barcode=payload.barcode,
            actor=auth_session.user,
        )
    except InvalidCategoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return ProductOut.model_validate(product)


@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    payload: UpdateProductRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> ProductOut:
    try:
        product = update_company_product(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            product_id=product_id,
            name=payload.name,
            sku=payload.sku,
            category_id=payload.category_id,
            description=payload.description,
            unit_of_measure=payload.unit_of_measure,
            barcode=payload.barcode,
            actor=auth_session.user,
        )
    except ProductNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidCategoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return ProductOut.model_validate(product)


@router.post("/generate-sku", response_model=GenerateSkuResponse)
def generate_sku(
    payload: GenerateSkuRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> GenerateSkuResponse:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        sku = generate_unique_sku(
            db,
            company_id=target_company_id,
            category_id=payload.category_id,
        )
    except InvalidCategoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return GenerateSkuResponse(sku=sku)


@router.patch("/{product_id}/status", response_model=ProductOut)
def update_product_status(
    product_id: uuid.UUID,
    payload: UpdateProductStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> ProductOut:
    try:
        product = set_product_active_status(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            product_id=product_id,
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except ProductNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ProductOut.model_validate(product)
