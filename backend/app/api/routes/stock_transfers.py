import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_transfer_admin_with_csrf,
    require_transfer_creator_with_csrf,
    require_transfer_executor_with_csrf,
    require_transfer_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.schemas.stock_transfers import (
    InTransitItemOut,
    PaginatedTransferResponse,
    StockTransferCreateIn,
    StockTransferDetailOut,
    StockTransferDispatchOut,
    StockTransferListItemOut,
    StockTransferReceiptOut,
    StockTransferUpdateIn,
    TransferApproveIn,
    TransferCancelIn,
    TransferDispatchIn,
    TransferReceiptIn,
    TransferRemarksIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.stock_transfer_service import (
    TransferError,
    approve_transfer,
    cancel_transfer,
    create_transfer,
    dispatch_transfer,
    get_transfer_detail,
    list_in_transit_items,
    list_transfer_receipts,
    list_transfers,
    receive_transfer,
    submit_transfer,
    update_draft_transfer,
)

router = APIRouter(prefix="/stock-transfers", tags=["stock-transfers"])


def _err(exc: TransferError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("", response_model=PaginatedTransferResponse[StockTransferListItemOut])
def list_transfers_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    source_warehouse_id: uuid.UUID | None = Query(default=None),
    destination_warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_transfer_reader),
    db: Session = Depends(get_db),
) -> PaginatedTransferResponse[StockTransferListItemOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    return list_transfers(
        db,
        company_id=scoped_cid,
        allowed_warehouse_ids=allowed_wh,
        search=search,
        status_filter=status_filter,
        source_warehouse_id=source_warehouse_id,
        destination_warehouse_id=destination_warehouse_id,
        product_id=product_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=StockTransferDetailOut, status_code=status.HTTP_201_CREATED)
def create_transfer_endpoint(
    payload: StockTransferCreateIn,
    auth_session: AuthenticatedSession = Depends(require_transfer_creator_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    target_cid = resolve_create_company_id(db, auth_session.user, payload.company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return create_transfer(db, company_id=target_cid, payload=payload, actor=auth_session.user, allowed_warehouse_ids=allowed_wh)
    except TransferError as exc:
        raise _err(exc) from exc


@router.get("/in-transit", response_model=list[InTransitItemOut])
def list_in_transit_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_transfer_reader),
    db: Session = Depends(get_db),
) -> list[InTransitItemOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    return list_in_transit_items(db, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh)


@router.get("/receipts", response_model=PaginatedTransferResponse[StockTransferReceiptOut])
def list_transfer_receipts_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    transfer_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_transfer_reader),
    db: Session = Depends(get_db),
) -> PaginatedTransferResponse[StockTransferReceiptOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    return list_transfer_receipts(db, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh, transfer_id=transfer_id, page=page, page_size=page_size)


@router.get("/{transfer_id}", response_model=StockTransferDetailOut)
def get_transfer_endpoint(
    transfer_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_transfer_reader),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_transfer_detail(db, transfer_id=transfer_id, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh)
    except TransferError as exc:
        raise _err(exc) from exc


@router.put("/{transfer_id}", response_model=StockTransferDetailOut)
def update_draft_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: StockTransferUpdateIn,
    auth_session: AuthenticatedSession = Depends(require_transfer_creator_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return update_draft_transfer(db, transfer_id=transfer_id, payload=payload, actor=auth_session.user, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh)
    except TransferError as exc:
        raise _err(exc) from exc


@router.post("/{transfer_id}/submit", response_model=StockTransferDetailOut)
def submit_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: TransferRemarksIn | None = None,
    auth_session: AuthenticatedSession = Depends(require_transfer_creator_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return submit_transfer(db, transfer_id=transfer_id, actor=auth_session.user, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh, remarks=payload.remarks if payload else None)
    except TransferError as exc:
        raise _err(exc) from exc


@router.post("/{transfer_id}/approve", response_model=StockTransferDetailOut)
def approve_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: TransferApproveIn | None = None,
    auth_session: AuthenticatedSession = Depends(require_transfer_admin_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    try:
        return approve_transfer(db, transfer_id=transfer_id, payload=payload or TransferApproveIn(), actor=auth_session.user, company_id=scoped_cid)
    except TransferError as exc:
        raise _err(exc) from exc


@router.post("/{transfer_id}/cancel", response_model=StockTransferDetailOut)
def cancel_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: TransferCancelIn,
    auth_session: AuthenticatedSession = Depends(require_transfer_admin_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    try:
        return cancel_transfer(db, transfer_id=transfer_id, actor=auth_session.user, company_id=scoped_cid, reason=payload.reason)
    except TransferError as exc:
        raise _err(exc) from exc


@router.post("/{transfer_id}/dispatch", response_model=StockTransferDispatchOut, status_code=status.HTTP_201_CREATED)
def dispatch_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: TransferDispatchIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_transfer_executor_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferDispatchOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return dispatch_transfer(db, transfer_id=transfer_id, payload=payload, actor=auth_session.user, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh, header_idempotency_key=idempotency_key)
    except TransferError as exc:
        raise _err(exc) from exc


@router.post("/{transfer_id}/receipts", response_model=StockTransferReceiptOut, status_code=status.HTTP_201_CREATED)
def receive_transfer_endpoint(
    transfer_id: uuid.UUID,
    payload: TransferReceiptIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_transfer_executor_with_csrf),
    db: Session = Depends(get_db),
) -> StockTransferReceiptOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return receive_transfer(db, transfer_id=transfer_id, payload=payload, actor=auth_session.user, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh, header_idempotency_key=idempotency_key)
    except TransferError as exc:
        raise _err(exc) from exc
