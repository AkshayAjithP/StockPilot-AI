import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_customer_reader,
    require_customer_writer_with_csrf,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.schemas.customers import CustomerCreateIn, CustomerOut, CustomerStatusIn, CustomerUpdateIn
from app.services.auth_service import AuthenticatedSession
from app.services.customer_service import (
    CustomerError,
    create_customer,
    get_customer_for_actor,
    list_customers,
    update_customer,
    update_customer_status,
)

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=list[CustomerOut])
def list_customers_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_customer_reader),
    db: Session = Depends(get_db),
) -> list[CustomerOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    return list_customers(db, company_id=scoped_company_id, search=search, is_active=is_active)  # type: ignore[return-value]


@router.get("/paginated")
def list_customers_paginated_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    is_active: bool | None = Query(default=None),
    sort_by: str = Query(default="name"),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_customer_reader),
    db: Session = Depends(get_db),
):
    from app.schemas.pagination import PaginatedResult
    from app.services.customer_service import list_customers_paginated

    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    rows, total, total_pages = list_customers_paginated(
        db,
        company_id=scoped_company_id,
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[CustomerOut](
        items=[CustomerOut.model_validate(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer_endpoint(
    customer_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_customer_reader),
    db: Session = Depends(get_db),
) -> CustomerOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    try:
        return get_customer_for_actor(db, customer_id=customer_id, company_id=scoped_company_id)  # type: ignore[return-value]
    except CustomerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer_endpoint(
    payload: CustomerCreateIn,
    auth_session: AuthenticatedSession = Depends(require_customer_writer_with_csrf),
    db: Session = Depends(get_db),
) -> CustomerOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        return create_customer(
            db, company_id=target_company_id, payload=payload, actor=auth_session.user
        )  # type: ignore[return-value]
    except CustomerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer_endpoint(
    customer_id: uuid.UUID,
    payload: CustomerUpdateIn,
    auth_session: AuthenticatedSession = Depends(require_customer_writer_with_csrf),
    db: Session = Depends(get_db),
) -> CustomerOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    try:
        return update_customer(
            db,
            customer_id=customer_id,
            company_id=scoped_company_id,
            payload=payload,
            actor=auth_session.user,
        )  # type: ignore[return-value]
    except CustomerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.patch("/{customer_id}/status", response_model=CustomerOut)
def update_customer_status_endpoint(
    customer_id: uuid.UUID,
    payload: CustomerStatusIn,
    auth_session: AuthenticatedSession = Depends(require_customer_writer_with_csrf),
    db: Session = Depends(get_db),
) -> CustomerOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    try:
        return update_customer_status(
            db,
            customer_id=customer_id,
            company_id=scoped_company_id,
            is_active=payload.is_active,
            actor=auth_session.user,
        )  # type: ignore[return-value]
    except CustomerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
