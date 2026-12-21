import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_so_admin_with_csrf,
    require_so_creator_with_csrf,
    require_so_fulfiller_with_csrf,
    require_so_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import SO_ADMIN_ROLES
from app.schemas.sales_orders import (
    GoodsIssueCreateIn,
    GoodsIssueOut,
    PaginatedSOResponse,
    ProductSalesHistoryItemOut,
    ReservationReconciliationResultOut,
    SalesHistorySummaryOut,
    SalesOrderCreateIn,
    SalesOrderDetailOut,
    SalesOrderLineOut,
    SalesOrderListItemOut,
    SalesOrderUpdateIn,
    SOApproveIn,
    SOCancelIn,
    SOTransitionRemarksIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.sales_order_service import (
    SOError,
    approve_sales_order,
    cancel_sales_order,
    create_sales_order,
    get_product_sales_history,
    get_reservation_reconciliation,
    get_sales_history,
    get_sales_order_detail,
    list_sales_orders,
    post_goods_issue,
    submit_sales_order,
    update_draft_sales_order,
)

router = APIRouter(prefix="/sales-orders", tags=["sales-orders"])


def _err(exc: SOError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("", response_model=PaginatedSOResponse[SalesOrderListItemOut])
def list_sales_orders_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    order_date_from: date | None = Query(default=None),
    order_date_to: date | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> PaginatedSOResponse[SalesOrderListItemOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return list_sales_orders(
            db,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            search=search,
            status_filter=status_filter,
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            order_date_from=order_date_from,
            order_date_to=order_date_to,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.post("", response_model=SalesOrderDetailOut, status_code=status.HTTP_201_CREATED)
def create_sales_order_endpoint(
    payload: SalesOrderCreateIn,
    auth_session: AuthenticatedSession = Depends(require_so_creator_with_csrf),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    target_cid = resolve_create_company_id(db, auth_session.user, payload.company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return create_sales_order(
            db, company_id=target_cid, payload=payload, actor=auth_session.user, allowed_warehouse_ids=allowed_wh
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.get("/reconciliation", response_model=ReservationReconciliationResultOut)
def get_reservation_reconciliation_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> ReservationReconciliationResultOut:
    if auth_session.user.role not in SO_ADMIN_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required for reconciliation.")
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    return get_reservation_reconciliation(db, company_id=scoped_cid, warehouse_id=warehouse_id)


@router.get("/history", response_model=SalesHistorySummaryOut)
def get_sales_history_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> SalesHistorySummaryOut:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_sales_history(
            db,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.get("/customers/{customer_id}/history", response_model=SalesHistorySummaryOut)
def get_customer_sales_history_endpoint(
    customer_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> SalesHistorySummaryOut:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    return get_sales_history(
        db,
        company_id=scoped_cid,
        allowed_warehouse_ids=allowed_wh,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.get("/products/{product_id}/history", response_model=PaginatedSOResponse[ProductSalesHistoryItemOut])
def get_product_sales_history_endpoint(
    product_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> PaginatedSOResponse[ProductSalesHistoryItemOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    return get_product_sales_history(
        db,
        product_id=product_id,
        company_id=scoped_cid,
        allowed_warehouse_ids=allowed_wh,
        page=page,
        page_size=page_size,
    )


@router.get("/{so_id}", response_model=SalesOrderDetailOut)
def get_sales_order_endpoint(
    so_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_sales_order_detail(db, so_id=so_id, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh)
    except SOError as exc:
        raise _err(exc) from exc


@router.get("/{so_id}/lines", response_model=list[SalesOrderLineOut])
def get_so_lines_endpoint(
    so_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> list[SalesOrderLineOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_sales_order_detail(db, so_id=so_id, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh).lines
    except SOError as exc:
        raise _err(exc) from exc


@router.put("/{so_id}", response_model=SalesOrderDetailOut)
def update_draft_so_endpoint(
    so_id: uuid.UUID,
    payload: SalesOrderUpdateIn,
    auth_session: AuthenticatedSession = Depends(require_so_creator_with_csrf),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return update_draft_sales_order(
            db,
            so_id=so_id,
            payload=payload,
            actor=auth_session.user,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.post("/{so_id}/submit", response_model=SalesOrderDetailOut)
def submit_so_endpoint(
    so_id: uuid.UUID,
    payload: SOTransitionRemarksIn | None = None,
    auth_session: AuthenticatedSession = Depends(require_so_creator_with_csrf),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return submit_sales_order(
            db,
            so_id=so_id,
            actor=auth_session.user,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            remarks=payload.remarks if payload else None,
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.post("/{so_id}/approve", response_model=SalesOrderDetailOut)
def approve_so_endpoint(
    so_id: uuid.UUID,
    payload: SOApproveIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_so_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    try:
        return approve_sales_order(
            db,
            so_id=so_id,
            payload=payload or SOApproveIn(),
            actor=auth_session.user,
            company_id=scoped_cid,
            header_idempotency_key=idempotency_key,
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.post("/{so_id}/cancel", response_model=SalesOrderDetailOut)
def cancel_so_endpoint(
    so_id: uuid.UUID,
    payload: SOCancelIn,
    auth_session: AuthenticatedSession = Depends(require_so_admin_with_csrf),
    db: Session = Depends(get_db),
) -> SalesOrderDetailOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    try:
        return cancel_sales_order(
            db, so_id=so_id, actor=auth_session.user, company_id=scoped_cid, reason=payload.reason
        )
    except SOError as exc:
        raise _err(exc) from exc


@router.post("/{so_id}/goods-issues", response_model=GoodsIssueOut, status_code=status.HTTP_201_CREATED)
def post_so_goods_issue_endpoint(
    so_id: uuid.UUID,
    payload: GoodsIssueCreateIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_so_fulfiller_with_csrf),
    db: Session = Depends(get_db),
) -> GoodsIssueOut:
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return post_goods_issue(
            db,
            so_id=so_id,
            payload=payload,
            actor=auth_session.user,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            header_idempotency_key=idempotency_key,
        )
    except SOError as exc:
        raise _err(exc) from exc
