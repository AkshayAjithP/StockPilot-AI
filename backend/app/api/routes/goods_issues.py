import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_so_fulfiller_with_csrf,
    require_so_reader,
    resolve_allowed_warehouse_ids,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.schemas.sales_orders import GoodsIssueCreateIn, GoodsIssueOut, PaginatedSOResponse
from app.services.auth_service import AuthenticatedSession
from app.services.sales_order_service import (
    SOError,
    get_goods_issue_detail,
    list_goods_issues,
    post_goods_issue,
)

router = APIRouter(prefix="/goods-issues", tags=["goods-issues"])


@router.get("", response_model=PaginatedSOResponse[GoodsIssueOut])
def list_goods_issues_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    sales_order_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> PaginatedSOResponse[GoodsIssueOut]:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return list_goods_issues(
            db,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            so_id=sales_order_id,
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except SOError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/{issue_id}", response_model=GoodsIssueOut)
def get_goods_issue_endpoint(
    issue_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_so_reader),
    db: Session = Depends(get_db),
) -> GoodsIssueOut:
    scoped_cid = resolve_list_company_id(auth_session.user, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_goods_issue_detail(
            db, issue_id=issue_id, company_id=scoped_cid, allowed_warehouse_ids=allowed_wh
        )
    except SOError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=GoodsIssueOut, status_code=status.HTTP_201_CREATED)
def post_goods_issue_endpoint(
    payload: GoodsIssueCreateIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_so_fulfiller_with_csrf),
    db: Session = Depends(get_db),
) -> GoodsIssueOut:
    if payload.sales_order_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="sales_order_id is required when posting to /goods-issues.",
        )
    scoped_cid = resolve_list_company_id(auth_session.user, None)
    allowed_wh = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return post_goods_issue(
            db,
            so_id=payload.sales_order_id,
            payload=payload,
            actor=auth_session.user,
            company_id=scoped_cid,
            allowed_warehouse_ids=allowed_wh,
            header_idempotency_key=idempotency_key,
        )
    except SOError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
