import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_reader,
    resolve_allowed_warehouse_ids,
    resolve_list_company_id,
    resolve_target_company_id,
    verify_csrf_for_session,
)
from app.db.session import get_db
from app.schemas.returns import (
    PaginatedReturnsOut,
    PurchaseReturnCreateIn,
    ReturnCancelIn,
    ReturnOut,
    SalesReturnCreateIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.inventory_service import InventoryError
from app.services.returns_service import (
    cancel_purchase_return,
    cancel_sales_return,
    create_purchase_return,
    create_sales_return,
    list_purchase_returns,
    list_sales_returns,
    post_purchase_return,
    post_sales_return,
)

router = APIRouter(prefix="/returns", tags=["Purchase & Sales Returns"])


# Purchase Returns
@router.get("/purchase", response_model=PaginatedReturnsOut)
def list_purchase_returns_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedReturnsOut:
    try:
        return list_purchase_returns(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            status_filter=status_filter,
            warehouse_id=warehouse_id,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/purchase", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
def create_purchase_return_endpoint(
    payload: PurchaseReturnCreateIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return create_purchase_return(
            db,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            payload=payload,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/purchase/{return_id}/post", response_model=ReturnOut)
def post_purchase_return_endpoint(
    return_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return post_purchase_return(
            db,
            return_id=return_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/purchase/{return_id}/cancel", response_model=ReturnOut)
def cancel_purchase_return_endpoint(
    return_id: uuid.UUID,
    payload: ReturnCancelIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return cancel_purchase_return(
            db,
            return_id=return_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# Sales Returns
@router.get("/sales", response_model=PaginatedReturnsOut)
def list_sales_returns_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedReturnsOut:
    try:
        return list_sales_returns(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            status_filter=status_filter,
            warehouse_id=warehouse_id,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/sales", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
def create_sales_return_endpoint(
    payload: SalesReturnCreateIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return create_sales_return(
            db,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            payload=payload,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/sales/{return_id}/post", response_model=ReturnOut)
def post_sales_return_endpoint(
    return_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return post_sales_return(
            db,
            return_id=return_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/sales/{return_id}/cancel", response_model=ReturnOut)
def cancel_sales_return_endpoint(
    return_id: uuid.UUID,
    payload: ReturnCancelIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReturnOut:
    try:
        return cancel_sales_return(
            db,
            return_id=return_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
