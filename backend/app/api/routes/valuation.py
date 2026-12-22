import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_inventory_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
    verify_csrf_for_session,
)
from app.db.session import get_db
from app.schemas.valuation import (
    OpeningCostIn,
    PaginatedValuationMovementsOut,
    ValuationBalanceOut,
    ValuationSummaryOut,
)
from app.services.auth_service import AuthenticatedSession
from app.services.inventory_service import InventoryError
from app.services.valuation_service import (
    get_valuation_summary,
    list_valuation_movements,
    set_opening_cost,
)

router = APIRouter(prefix="/valuation", tags=["Inventory Valuation"])


@router.get("/summary", response_model=ValuationSummaryOut)
def get_valuation_summary_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> ValuationSummaryOut:
    try:
        return get_valuation_summary(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            warehouse_id=warehouse_id,
            product_id=product_id,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/movements", response_model=PaginatedValuationMovementsOut)
def list_valuation_movements_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedValuationMovementsOut:
    try:
        return list_valuation_movements(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            warehouse_id=warehouse_id,
            product_id=product_id,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/opening-cost", response_model=ValuationBalanceOut, status_code=status.HTTP_201_CREATED)
def set_opening_cost_endpoint(
    payload: OpeningCostIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ValuationBalanceOut:
    try:
        target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
        return set_opening_cost(
            db,
            company_id=target_company_id,
            payload=payload,
            actor=auth_session.user,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
