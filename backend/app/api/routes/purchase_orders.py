import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_po_admin_with_csrf,
    require_po_creator_with_csrf,
    require_po_reader,
    require_po_receiver_with_csrf,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import PO_ADMIN_ROLES
from app.schemas.purchase_orders import (
    GoodsReceiptCreateIn,
    GoodsReceiptOut,
    IncomingReconciliationResultOut,
    PaginatedPOResponse,
    POCancelIn,
    POTransitionRemarksIn,
    ProductPriceHistoryItemOut,
    PurchaseHistorySummaryOut,
    PurchaseOrderCreateIn,
    PurchaseOrderDetailOut,
    PurchaseOrderLineOut,
    PurchaseOrderListItemOut,
    PurchaseOrderUpdateIn,
)
from app.services.auth_service import AuthenticatedSession
from app.services.purchase_order_service import (
    POError,
    approve_purchase_order,
    cancel_purchase_order,
    create_purchase_order,
    get_goods_receipt_detail,
    get_incoming_reconciliation,
    get_product_purchase_history,
    get_purchase_history,
    get_purchase_order_detail,
    list_goods_receipts,
    list_po_lines,
    list_purchase_orders,
    post_goods_receipt,
    submit_purchase_order,
    update_draft_purchase_order,
)

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])


def _handle_po_error(exc: POError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("", response_model=PaginatedPOResponse[PurchaseOrderListItemOut])
def get_purchase_orders_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    supplier_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    po_date_from: date | None = Query(default=None),
    po_date_to: date | None = Query(default=None),
    expected_from: date | None = Query(default=None),
    expected_to: date | None = Query(default=None),
    has_outstanding: bool | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PaginatedPOResponse[PurchaseOrderListItemOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return list_purchase_orders(
            db,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            search=search,
            status_filter=status_filter,
            supplier_id=supplier_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            po_date_from=po_date_from,
            po_date_to=po_date_to,
            expected_from=expected_from,
            expected_to=expected_to,
            has_outstanding=has_outstanding,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.post("", response_model=PurchaseOrderDetailOut, status_code=status.HTTP_201_CREATED)
def create_purchase_order_endpoint(
    payload: PurchaseOrderCreateIn,
    auth_session: AuthenticatedSession = Depends(require_po_creator_with_csrf),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return create_purchase_order(
            db,
            company_id=target_company_id,
            payload=payload,
            actor=auth_session.user,
            allowed_warehouse_ids=allowed_warehouses,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


# --- Static sub-routes registered BEFORE /{po_id} ---


@router.get("/reconciliation", response_model=IncomingReconciliationResultOut)
def get_incoming_reconciliation_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> IncomingReconciliationResultOut:
    if auth_session.user.role not in PO_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required for reconciliation.",
        )
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    return get_incoming_reconciliation(db, company_id=scoped_company_id, warehouse_id=warehouse_id)


@router.get("/history", response_model=PurchaseHistorySummaryOut)
def get_purchase_history_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PurchaseHistorySummaryOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_purchase_history(
            db,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            supplier_id=supplier_id,
            warehouse_id=warehouse_id,
            status_filter=status_filter,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.get("/suppliers/{supplier_id}/history", response_model=PurchaseHistorySummaryOut)
def get_supplier_purchase_history_endpoint(
    supplier_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PurchaseHistorySummaryOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_purchase_history(
            db,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            supplier_id=supplier_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.get(
    "/products/{product_id}/history",
    response_model=PaginatedPOResponse[ProductPriceHistoryItemOut],
)
def get_product_purchase_history_endpoint(
    product_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PaginatedPOResponse[ProductPriceHistoryItemOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    return get_product_purchase_history(
        db,
        product_id=product_id,
        company_id=scoped_company_id,
        allowed_warehouse_ids=allowed_warehouses,
        page=page,
        page_size=page_size,
    )


@router.get("/receipts", response_model=PaginatedPOResponse[GoodsReceiptOut])
def list_goods_receipts_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    po_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PaginatedPOResponse[GoodsReceiptOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return list_goods_receipts(
            db,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            po_id=po_id,
            supplier_id=supplier_id,
            warehouse_id=warehouse_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.get("/receipts/{receipt_id}", response_model=GoodsReceiptOut)
def get_goods_receipt_endpoint(
    receipt_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> GoodsReceiptOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_goods_receipt_detail(
            db,
            receipt_id=receipt_id,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


# --- Parameterized PO routes ---


@router.get("/{po_id}", response_model=PurchaseOrderDetailOut)
def get_purchase_order_endpoint(
    po_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return get_purchase_order_detail(
            db,
            po_id=po_id,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.put("/{po_id}", response_model=PurchaseOrderDetailOut)
def update_draft_po_endpoint(
    po_id: uuid.UUID,
    payload: PurchaseOrderUpdateIn,
    auth_session: AuthenticatedSession = Depends(require_po_creator_with_csrf),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return update_draft_purchase_order(
            db,
            po_id=po_id,
            payload=payload,
            actor=auth_session.user,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.post("/{po_id}/submit", response_model=PurchaseOrderDetailOut)
def submit_po_endpoint(
    po_id: uuid.UUID,
    payload: POTransitionRemarksIn | None = None,
    auth_session: AuthenticatedSession = Depends(require_po_creator_with_csrf),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return submit_purchase_order(
            db,
            po_id=po_id,
            actor=auth_session.user,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            remarks=payload.remarks if payload else None,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.post("/{po_id}/approve", response_model=PurchaseOrderDetailOut)
def approve_po_endpoint(
    po_id: uuid.UUID,
    payload: POTransitionRemarksIn | None = None,
    auth_session: AuthenticatedSession = Depends(require_po_admin_with_csrf),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    try:
        return approve_purchase_order(
            db,
            po_id=po_id,
            actor=auth_session.user,
            company_id=scoped_company_id,
            remarks=payload.remarks if payload else None,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.post("/{po_id}/cancel", response_model=PurchaseOrderDetailOut)
def cancel_po_endpoint(
    po_id: uuid.UUID,
    payload: POCancelIn,
    auth_session: AuthenticatedSession = Depends(require_po_admin_with_csrf),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    try:
        return cancel_purchase_order(
            db,
            po_id=po_id,
            actor=auth_session.user,
            company_id=scoped_company_id,
            reason=payload.reason,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.get("/{po_id}/lines", response_model=list[PurchaseOrderLineOut])
def get_po_lines_endpoint(
    po_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_po_reader),
    db: Session = Depends(get_db),
) -> list[PurchaseOrderLineOut]:
    scoped_company_id = resolve_list_company_id(auth_session.user, company_id)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return list_po_lines(
            db,
            po_id=po_id,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc


@router.post(
    "/{po_id}/receipts",
    response_model=GoodsReceiptOut,
    status_code=status.HTTP_201_CREATED,
)
def post_goods_receipt_endpoint(
    po_id: uuid.UUID,
    payload: GoodsReceiptCreateIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_po_receiver_with_csrf),
    db: Session = Depends(get_db),
) -> GoodsReceiptOut:
    scoped_company_id = resolve_list_company_id(auth_session.user, None)
    allowed_warehouses = resolve_allowed_warehouse_ids(auth_session.user)
    try:
        return post_goods_receipt(
            db,
            po_id=po_id,
            payload=payload,
            actor=auth_session.user,
            company_id=scoped_company_id,
            allowed_warehouse_ids=allowed_warehouses,
            header_idempotency_key=idempotency_key,
        )
    except POError as exc:
        raise _handle_po_error(exc) from exc
