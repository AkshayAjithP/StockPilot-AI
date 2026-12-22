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
from app.schemas.categories import (
    CategoryOut,
    CreateCategoryRequest,
    UpdateCategoryRequest,
    UpdateCategoryStatusRequest,
)
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.category_service import (
    CategoryNotFoundError,
    create_company_category,
    list_company_categories,
    set_category_active_status,
    update_company_category,
)

router = APIRouter(prefix="/categories", tags=["Category Management"])


@router.get("", response_model=list[CategoryOut])
def list_categories(
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> list[CategoryOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    categories = list_company_categories(db, scoped_company_id)
    return [CategoryOut.model_validate(c) for c in categories]


@router.get("/paginated")
def list_categories_paginated(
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
    from app.services.category_service import list_company_categories_paginated

    rows, total, total_pages = list_company_categories_paginated(
        db,
        resolve_list_company_id(auth_session.user, company_id),
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[CategoryOut](
        items=[CategoryOut.model_validate(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{category_id}", response_model=CategoryOut)
def get_category(
    category_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
) -> CategoryOut:
    from app.services.category_service import _get_company_category

    try:
        category = _get_company_category(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            category_id=category_id,
        )
    except CategoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return CategoryOut.model_validate(category)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CreateCategoryRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> CategoryOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        category = create_company_category(
            db,
            company_id=target_company_id,
            name=payload.name,
            code=payload.code,
            description=payload.description,
            actor=auth_session.user,
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return CategoryOut.model_validate(category)


@router.put("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: uuid.UUID,
    payload: UpdateCategoryRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> CategoryOut:
    try:
        category = update_company_category(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            category_id=category_id,
            name=payload.name,
            code=payload.code,
            description=payload.description,
            actor=auth_session.user,
        )
    except CategoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return CategoryOut.model_validate(category)


@router.patch("/{category_id}/status", response_model=CategoryOut)
def update_category_status(
    category_id: uuid.UUID,
    payload: UpdateCategoryStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
) -> CategoryOut:
    try:
        category = set_category_active_status(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            category_id=category_id,
            is_active=payload.is_active,
            actor=auth_session.user,
        )
    except CategoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return CategoryOut.model_validate(category)
