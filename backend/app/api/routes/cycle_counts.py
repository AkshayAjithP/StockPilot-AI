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
from app.schemas.cycle_counts import (
    CycleCountCancelIn,
    CycleCountCreateIn,
    CycleCountDetailOut,
    CycleCountEntryIn,
    PaginatedCycleCountsOut,
    ReconcileResultOut,
)
from app.services.auth_service import AuthenticatedSession
from app.services.cycle_count_service import (
    cancel_cycle_count_session,
    complete_cycle_count_session,
    create_cycle_count_session,
    get_cycle_count_detail,
    list_cycle_count_sessions,
    reconcile_cycle_count_via_g07,
    record_cycle_count_entry,
    start_cycle_count_session,
    submit_cycle_count_for_review,
)
from app.services.inventory_service import InventoryError

router = APIRouter(prefix="/inventory/cycle-counts", tags=["Cycle Counting"])


@router.get("", response_model=PaginatedCycleCountsOut)
def list_sessions_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> PaginatedCycleCountsOut:
    try:
        return list_cycle_count_sessions(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            status_filter=status_filter,
            warehouse_id=warehouse_id,
            search=search,
            page=page,
            page_size=page_size,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=CycleCountDetailOut, status_code=status.HTTP_201_CREATED)
def create_session_endpoint(
    payload: CycleCountCreateIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        target_company_id = resolve_create_company_id(db, auth_session.user, payload.company_id)
        return create_cycle_count_session(
            db,
            actor=auth_session.user,
            company_id=target_company_id,
            payload=payload,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/{session_id}", response_model=CycleCountDetailOut)
def get_session_endpoint(
    session_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_inventory_reader),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return get_cycle_count_detail(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{session_id}/start", response_model=CycleCountDetailOut)
def start_session_endpoint(
    session_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return start_cycle_count_session(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.put("/{session_id}/lines/{line_id}", response_model=CycleCountDetailOut)
def record_entry_endpoint(
    session_id: uuid.UUID,
    line_id: uuid.UUID,
    payload: CycleCountEntryIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return record_cycle_count_entry(
            db,
            session_id=session_id,
            line_id=line_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            counted_qty=payload.counted_qty,
            notes=payload.notes,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{session_id}/submit", response_model=CycleCountDetailOut)
def submit_session_endpoint(
    session_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return submit_cycle_count_for_review(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{session_id}/reconcile", response_model=ReconcileResultOut)
def reconcile_session_endpoint(
    session_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> ReconcileResultOut:
    try:
        return reconcile_cycle_count_via_g07(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{session_id}/complete", response_model=CycleCountDetailOut)
def complete_session_endpoint(
    session_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return complete_cycle_count_session(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{session_id}/cancel", response_model=CycleCountDetailOut)
def cancel_session_endpoint(
    session_id: uuid.UUID,
    payload: CycleCountCancelIn,
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
    db: Session = Depends(get_db),
) -> CycleCountDetailOut:
    try:
        return cancel_cycle_count_session(
            db,
            session_id=session_id,
            actor=auth_session.user,
            company_id=resolve_target_company_id(auth_session.user),
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            reason=payload.reason,
        )
    except InventoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
