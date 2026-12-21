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
        return create_customer(db, company_id=target_company_id, payload=payload)  # type: ignore[return-value]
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
        return update_customer(db, customer_id=customer_id, company_id=scoped_company_id, payload=payload)  # type: ignore[return-value]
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
            db, customer_id=customer_id, company_id=scoped_company_id, is_active=payload.is_active
        )  # type: ignore[return-value]
    except CustomerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
