import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
    resolve_target_company_id,
    verify_csrf_for_session,
)
from app.db.session import get_db
from app.schemas.stock_adjustment_requests import (
    AdjustmentApproveIn,
    AdjustmentCancelIn,
    AdjustmentRejectIn,
    AdjustmentRequestCreateIn,
    AdjustmentRequestOut,
    PaginatedAdjustmentRequestsOut,
)
from app.services.auth_service import AuthenticatedSession
from app.services.inventory_service import InventoryError
from app.services.stock_adjustment_approval_service import (
    approve_adjustment_request,
    cancel_adjustment_request,
    create_adjustment_request,
    get_adjustment_request,
    list_adjustment_requests,
    reject_adjustment_request,
)

router = APIRouter(
    prefix="/inventory/adjustment-requests",
    tags=["Stock Adjustment Approvals"],
)


@router.get("", response_model=PaginatedAdjustmentRequestsOut)
def list_requests_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    reason_code: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedAdjustmentRequestsOut:
    try:
        return list_adjustment_requests(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            status_filter=status_filter,
            warehouse_id=warehouse_id,
            product_id=product_id,
            reason_code=reason_code,
            search=search,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=AdjustmentRequestOut, status_code=status.HTTP_201_CREATED)
def create_request_endpoint(
    payload: AdjustmentRequestCreateIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> AdjustmentRequestOut:
    try:
        target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
        return create_adjustment_request(
            db,
            actor=auth_session.user,
            company_id=target_company_id,
            payload=payload,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/{request_id}", response_model=AdjustmentRequestOut)
def get_request_endpoint(
    request_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> AdjustmentRequestOut:
    try:
        return get_adjustment_request(
            db,
            request_id=request_id,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{request_id}/approve", response_model=AdjustmentRequestOut)
def approve_request_endpoint(
    request_id: uuid.UUID,
    payload: AdjustmentApproveIn | None = None,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> AdjustmentRequestOut:
    try:
        return approve_adjustment_request(
            db,
            request_id=request_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            decision_notes=payload.decision_notes if payload else None,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{request_id}/reject", response_model=AdjustmentRequestOut)
def reject_request_endpoint(
    request_id: uuid.UUID,
    payload: AdjustmentRejectIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> AdjustmentRequestOut:
    try:
        return reject_adjustment_request(
            db,
            request_id=request_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{request_id}/cancel", response_model=AdjustmentRequestOut)
def cancel_request_endpoint(
    request_id: uuid.UUID,
    payload: AdjustmentCancelIn | None = None,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> AdjustmentRequestOut:
    try:
        return cancel_adjustment_request(
            db,
            request_id=request_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason if payload else None,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
