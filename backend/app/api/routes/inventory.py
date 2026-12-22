import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_adjuster_with_csrf,
    require_inventory_admin_with_csrf,
    require_inventory_reader,
    require_inventory_settings_with_csrf,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
    resolve_target_company_id,
)
from app.db.session import get_db
from app.models import INVENTORY_ADMIN_ROLES
from app.schemas.inventory import (
    InventoryBalanceItemOut,
    InventoryDetailOut,
    InventoryReconciliationResultOut,
    InventorySummaryOut,
    InventoryThresholdRequest,
    OpeningStockRequest,
    PaginatedResponse,
    ProductInventoryViewOut,
    ReverseAdjustmentRequest,
    StockAdjustmentRequest,
    StockAdjustmentResultOut,
    StockLedgerItemOut,
    WarehouseInventoryViewOut,
)
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession
from app.services.inventory_service import (
    InventoryError,
    create_opening_stock,
    create_stock_adjustment,
    get_inventory_detail,
    get_inventory_reconciliation,
    get_inventory_summary,
    get_product_inventory_view,
    get_warehouse_inventory_view,
    list_inventory_balances,
    list_stock_ledger,
    reverse_stock_adjustment,
    update_low_stock_threshold,
)

router = APIRouter(prefix="/inventory", tags=["Inventory Management"])


@router.get("/summary", response_model=InventorySummaryOut)
def get_summary(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> InventorySummaryOut:
    try:
        return get_inventory_summary(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/reconciliation", response_model=InventoryReconciliationResultOut)
def get_reconciliation(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> InventoryReconciliationResultOut:
    if auth_session.user.role not in INVENTORY_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required to view reconciliation.",
        )
    try:
        return get_inventory_reconciliation(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            allowed_warehouse_ids=None,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/ledger", response_model=PaginatedResponse[StockLedgerItemOut])
def get_ledger(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    movement_type: str | None = Query(default=None),
    reference_type: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    created_by: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedResponse[StockLedgerItemOut]:
    try:
        return list_stock_ledger(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            reference_type=reference_type,
            date_from=date_from,
            date_to=date_to,
            created_by=created_by,
            search=search,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/transactions", response_model=PaginatedResponse[StockLedgerItemOut])
def get_transactions(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    movement_type: str | None = Query(default=None),
    reference_type: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    created_by: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedResponse[StockLedgerItemOut]:
    try:
        return list_stock_ledger(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            reference_type=reference_type,
            date_from=date_from,
            date_to=date_to,
            created_by=created_by,
            search=search,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/products/{product_id}", response_model=ProductInventoryViewOut)
def get_product_stock(
    product_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> ProductInventoryViewOut:
    try:
        return get_product_inventory_view(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            product_id=product_id,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/warehouses/{warehouse_id}", response_model=WarehouseInventoryViewOut)
def get_warehouse_stock(
    warehouse_id: uuid.UUID,
    company_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    stock_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> WarehouseInventoryViewOut:
    try:
        return get_warehouse_inventory_view(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            category_id=category_id,
            stock_status=stock_status,
            search=search,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("", response_model=PaginatedResponse[InventoryBalanceItemOut])
def list_inventory(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    stock_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedResponse[InventoryBalanceItemOut]:
    try:
        return list_inventory_balances(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            category_id=category_id,
            stock_status=stock_status,
            search=search,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/opening-stock",
    response_model=StockAdjustmentResultOut,
    status_code=status.HTTP_201_CREATED,
)
def post_opening_stock(
    payload: OpeningStockRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_inventory_admin_with_csrf),
    db: Session = Depends(get_db),
) -> StockAdjustmentResultOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        result = create_opening_stock(
            db,
            actor=auth_session.user,
            company_id=target_company_id,
            warehouse_id=payload.warehouse_id,
            product_id=payload.product_id,
            quantity=payload.quantity,
            transaction_date=payload.transaction_date,
            remarks=payload.remarks,
            idempotency_key=idempotency_key,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    record_audit_event_safe(
        db,
        action="inventory.opening_stock.created",
        entity_type="inventory",
        entity_id=payload.product_id,
        actor=auth_session.user,
        company_id=target_company_id,
        warehouse_id=payload.warehouse_id,
        changes={"quantity": str(payload.quantity)},
        metadata={"remarks": payload.remarks},
    )
    return result


@router.post(
    "/adjustments",
    response_model=StockAdjustmentResultOut,
    status_code=status.HTTP_201_CREATED,
)
def post_stock_adjustment(
    payload: StockAdjustmentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
) -> StockAdjustmentResultOut:
    target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
    try:
        result = create_stock_adjustment(
            db,
            actor=auth_session.user,
            company_id=target_company_id,
            warehouse_id=payload.warehouse_id,
            product_id=payload.product_id,
            adjustment_type=payload.adjustment_type,
            quantity=payload.quantity,
            reason_code=payload.reason_code,
            remarks=payload.remarks,
            transaction_date=payload.transaction_date,
            reversal_of_ledger_id=payload.reversal_of_ledger_id,
            idempotency_key=idempotency_key,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    record_audit_event_safe(
        db,
        action="inventory.adjustment.created",
        entity_type="inventory",
        entity_id=payload.product_id,
        actor=auth_session.user,
        company_id=target_company_id,
        warehouse_id=payload.warehouse_id,
        changes={
            "adjustment_type": str(payload.adjustment_type),
            "quantity": str(payload.quantity),
        },
        metadata={"reason_code": payload.reason_code, "remarks": payload.remarks},
    )
    return result


@router.post(
    "/adjustments/{ledger_id}/reverse",
    response_model=StockAdjustmentResultOut,
    status_code=status.HTTP_201_CREATED,
)
def post_reverse_adjustment(
    ledger_id: uuid.UUID,
    payload: ReverseAdjustmentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_session: AuthenticatedSession = Depends(require_inventory_adjuster_with_csrf),
    db: Session = Depends(get_db),
) -> StockAdjustmentResultOut:
    try:
        result = reverse_stock_adjustment(
            db,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            ledger_id=ledger_id,
            reason_code=payload.reason_code,
            remarks=payload.remarks,
            transaction_date=payload.transaction_date,
            idempotency_key=idempotency_key,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    record_audit_event_safe(
        db,
        action="inventory.adjustment.reversed",
        entity_type="inventory",
        entity_id=ledger_id,
        actor=auth_session.user,
        company_id=getattr(result, "company_id", None) or auth_session.user.company_id,
        warehouse_id=getattr(getattr(result, "balance", None), "warehouse_id", None),
        metadata={"reason_code": payload.reason_code, "remarks": payload.remarks},
    )
    return result


@router.get("/{warehouse_id}/{product_id}", response_model=InventoryDetailOut)
def get_balance_detail(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> InventoryDetailOut:
    try:
        return get_inventory_detail(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            warehouse_id=warehouse_id,
            product_id=product_id,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.patch("/{warehouse_id}/{product_id}/threshold", response_model=InventoryBalanceItemOut)
def patch_low_stock_threshold(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    payload: InventoryThresholdRequest,
    auth_session: AuthenticatedSession = Depends(require_inventory_settings_with_csrf),
    db: Session = Depends(get_db),
) -> InventoryBalanceItemOut:
    try:
        result = update_low_stock_threshold(
            db,
            company_id=resolve_target_company_id(auth_session.user),
            warehouse_id=warehouse_id,
            product_id=product_id,
            low_stock_threshold=payload.low_stock_threshold,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    record_audit_event_safe(
        db,
        action="inventory.threshold.updated",
        entity_type="inventory",
        entity_id=product_id,
        actor=auth_session.user,
        company_id=getattr(result, "company_id", None) or auth_session.user.company_id,
        warehouse_id=warehouse_id,
        changes={"low_stock_threshold": str(payload.low_stock_threshold)},
    )
    return result
