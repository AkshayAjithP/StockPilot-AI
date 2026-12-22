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
from app.schemas.document_reversals import (
    DocumentReversalOut,
    PaginatedDocumentReversalsOut,
    ReverseDocumentIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.document_reversal_service import (
    get_document_reversal,
    list_document_reversals,
    reverse_goods_issue,
    reverse_goods_receipt,
)
from app.services.inventory_service import InventoryError

router = APIRouter(prefix="/reversals", tags=["Document Reversals"])


@router.get("", response_model=PaginatedDocumentReversalsOut)
def list_reversals_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    document_type: str | None = Query(default=None),
    original_document_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedDocumentReversalsOut:
    try:
        return list_document_reversals(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            document_type=document_type,
            original_document_id=original_document_id,
            warehouse_id=warehouse_id,
            search=search,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/{reversal_id}", response_model=DocumentReversalOut)
def get_reversal_endpoint(
    reversal_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> DocumentReversalOut:
    try:
        return get_document_reversal(
            db,
            reversal_id=reversal_id,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/goods-receipts/{receipt_id}",
    response_model=DocumentReversalOut,
    status_code=status.HTTP_201_CREATED,
)
def reverse_goods_receipt_endpoint(
    receipt_id: uuid.UUID,
    payload: ReverseDocumentIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> DocumentReversalOut:
    try:
        return reverse_goods_receipt(
            db,
            receipt_id=receipt_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
            notes=payload.notes,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/goods-issues/{issue_id}",
    response_model=DocumentReversalOut,
    status_code=status.HTTP_201_CREATED,
)
def reverse_goods_issue_endpoint(
    issue_id: uuid.UUID,
    payload: ReverseDocumentIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> DocumentReversalOut:
    try:
        return reverse_goods_issue(
            db,
            issue_id=issue_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
            notes=payload.notes,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
