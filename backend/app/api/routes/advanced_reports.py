"""G-23 — Advanced Reports: XLSX Exports, Scheduled Reports, and Historical FX Conversion."""

import hmac
import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin_with_csrf,
    require_report_reader,
    resolve_allowed_warehouse_ids,
    resolve_create_company_id,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import (
    Customer,
    ExchangeRate,
    InventoryBalance,
    InventoryBatch,
    InventoryCostBalance,
    PurchaseOrder,
    PurchaseReturn,
    ReportSchedule,
    ReportScheduleRun,
    SalesOrder,
    SalesReturn,
    StockLedgerEntry,
    StockTransfer,
    Supplier,
    User,
    UserRole,
)
from app.services.auth_service import AuthenticatedSession
from app.services.xlsx_service import build_xlsx_bytes

router = APIRouter(prefix="/reports", tags=["Advanced Reports (G-23)"])

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SUPPORTED_EXPORTS = frozenset(
    {
        "inventory-balances",
        "valuation",
        "stock-ledger",
        "purchase-orders",
        "sales-orders",
        "stock-transfers",
        "purchase-returns",
        "sales-returns",
        "suppliers",
        "customers",
        "low-stock",
        "expiry-alerts",
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _collect_report_rows(
    db: Session,
    *,
    report_type: str,
    actor: User,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    limit: int = 5000,
) -> tuple[str, list[str], list[list[Any]]]:
    allowed_wh = resolve_allowed_warehouse_ids(actor)
    if warehouse_id is not None and allowed_wh is not None and warehouse_id not in allowed_wh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

    if report_type == "inventory-balances":
        stmt = select(InventoryBalance)
        if company_id is not None:
            stmt = stmt.where(InventoryBalance.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(InventoryBalance.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
        items = db.scalars(stmt.limit(limit)).all()
        return (
            "Inventory Balances",
            ["Warehouse ID", "Product ID", "On Hand", "Reserved", "Incoming", "Low Stock Threshold"],
            [[str(x.warehouse_id), str(x.product_id), float(x.on_hand_qty), float(x.reserved_qty), float(x.incoming_qty), float(x.low_stock_threshold) if x.low_stock_threshold is not None else ""] for x in items],
        )

    if report_type == "valuation":
        stmt = select(InventoryCostBalance)
        if company_id is not None:
            stmt = stmt.where(InventoryCostBalance.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(InventoryCostBalance.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryCostBalance.warehouse_id == warehouse_id)
        items = db.scalars(stmt.limit(limit)).all()
        return (
            "Inventory Valuation",
            ["Warehouse ID", "Product ID", "Currency", "Is Valued", "Avg Unit Cost", "Total Value"],
            [[str(x.warehouse_id), str(x.product_id), x.currency, x.is_valued, float(x.average_unit_cost) if x.average_unit_cost is not None else "", float(x.total_value) if x.total_value is not None else ""] for x in items],
        )

    if report_type == "stock-ledger":
        stmt = select(StockLedgerEntry)
        if company_id is not None:
            stmt = stmt.where(StockLedgerEntry.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(StockLedgerEntry.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(StockLedgerEntry.warehouse_id == warehouse_id)
        items = db.scalars(stmt.order_by(StockLedgerEntry.created_at.desc()).limit(limit)).all()
        return (
            "Stock Ledger",
            ["Date", "Movement Type", "Warehouse ID", "Product ID", "Delta", "New On Hand", "Reason"],
            [[str(x.transaction_date), x.movement_type, str(x.warehouse_id), str(x.product_id), float(x.quantity_delta), float(x.new_on_hand), x.reason_code or ""] for x in items],
        )

    if report_type == "purchase-orders":
        if actor.role == UserRole.WAREHOUSE_STAFF.value:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
        stmt = select(PurchaseOrder)
        if company_id is not None:
            stmt = stmt.where(PurchaseOrder.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(PurchaseOrder.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
        items = db.scalars(stmt.order_by(PurchaseOrder.created_at.desc()).limit(limit)).all()
        return (
            "Purchase Orders",
            ["PO Number", "PO Date", "Status", "Currency", "Subtotal", "Tax", "Grand Total"],
            [[x.po_number, str(x.po_date), x.status, x.currency_code, float(x.subtotal_amount), float(x.tax_amount), float(x.grand_total)] for x in items],
        )

    if report_type == "sales-orders":
        stmt = select(SalesOrder)
        if company_id is not None:
            stmt = stmt.where(SalesOrder.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(SalesOrder.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(SalesOrder.warehouse_id == warehouse_id)
        items = db.scalars(stmt.order_by(SalesOrder.created_at.desc()).limit(limit)).all()
        return (
            "Sales Orders",
            ["SO Number", "Order Date", "Status", "Currency", "Subtotal", "Tax", "Grand Total"],
            [[x.so_number, str(x.order_date), x.status, x.currency_code, float(x.subtotal_amount), float(x.tax_amount), float(x.grand_total)] for x in items],
        )

    if report_type == "stock-transfers":
        stmt = select(StockTransfer)
        if company_id is not None:
            stmt = stmt.where(StockTransfer.company_id == company_id)
        items = db.scalars(stmt.order_by(StockTransfer.created_at.desc()).limit(limit)).all()
        return (
            "Stock Transfers",
            ["Transfer #", "Transfer Date", "Status", "Source WH", "Dest WH"],
            [[x.transfer_number, str(x.transfer_date), x.status, str(x.source_warehouse_id), str(x.destination_warehouse_id)] for x in items],
        )

    if report_type == "purchase-returns":
        stmt = select(PurchaseReturn)
        if company_id is not None:
            stmt = stmt.where(PurchaseReturn.company_id == company_id)
        items = db.scalars(stmt.order_by(PurchaseReturn.created_at.desc()).limit(limit)).all()
        return (
            "Purchase Returns",
            ["Return #", "Status", "Reason", "Created At"],
            [[x.return_number, x.status, x.reason, str(x.created_at)] for x in items],
        )

    if report_type == "sales-returns":
        stmt = select(SalesReturn)
        if company_id is not None:
            stmt = stmt.where(SalesReturn.company_id == company_id)
        items = db.scalars(stmt.order_by(SalesReturn.created_at.desc()).limit(limit)).all()
        return (
            "Sales Returns",
            ["Return #", "Status", "Reason", "Created At"],
            [[x.return_number, x.status, x.reason, str(x.created_at)] for x in items],
        )

    if report_type == "suppliers":
        if actor.role == UserRole.WAREHOUSE_STAFF.value:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
        stmt = select(Supplier)
        if company_id is not None:
            stmt = stmt.where(Supplier.company_id == company_id)
        items = db.scalars(stmt.order_by(Supplier.name.asc()).limit(limit)).all()
        return (
            "Suppliers",
            ["Code", "Name", "Contact", "Email", "Phone", "Active"],
            [[x.code, x.name, x.contact_person or "", x.email or "", x.phone or "", x.is_active] for x in items],
        )

    if report_type == "customers":
        stmt = select(Customer)
        if company_id is not None:
            stmt = stmt.where(Customer.company_id == company_id)
        items = db.scalars(stmt.order_by(Customer.name.asc()).limit(limit)).all()
        return (
            "Customers",
            ["Code", "Name", "Contact", "Email", "Phone", "Active"],
            [[x.code, x.name, x.contact_person or "", x.email or "", x.phone or "", x.is_active] for x in items],
        )

    if report_type == "low-stock":
        stmt = select(InventoryBalance).where(
            InventoryBalance.low_stock_threshold.is_not(None),
            InventoryBalance.on_hand_qty <= InventoryBalance.low_stock_threshold,
        )
        if company_id is not None:
            stmt = stmt.where(InventoryBalance.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(InventoryBalance.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
        items = db.scalars(stmt.limit(limit)).all()
        return (
            "Low Stock",
            ["Warehouse ID", "Product ID", "On Hand", "Threshold"],
            [[str(x.warehouse_id), str(x.product_id), float(x.on_hand_qty), float(x.low_stock_threshold or 0)] for x in items],
        )

    if report_type == "expiry-alerts":
        cutoff = date.today() + timedelta(days=30)
        stmt = select(InventoryBatch).where(
            InventoryBatch.expiry_date.is_not(None),
            InventoryBatch.expiry_date <= cutoff,
            InventoryBatch.quantity_on_hand > 0,
        )
        if company_id is not None:
            stmt = stmt.where(InventoryBatch.company_id == company_id)
        if allowed_wh is not None:
            stmt = stmt.where(InventoryBatch.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryBatch.warehouse_id == warehouse_id)
        items = db.scalars(stmt.order_by(InventoryBatch.expiry_date.asc()).limit(limit)).all()
        return (
            "Expiry Alerts",
            ["Batch #", "Warehouse ID", "Product ID", "Expiry Date", "Qty On Hand", "Status"],
            [[x.batch_number, str(x.warehouse_id), str(x.product_id), str(x.expiry_date), float(x.quantity_on_hand), x.status] for x in items],
        )

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unsupported export type '{report_type}'.")


@router.get("/export/{report_type}.xlsx")
def export_report_xlsx(
    report_type: str,
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    if report_type not in SUPPORTED_EXPORTS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unsupported export type '{report_type}'.")
    scoped_co = resolve_list_company_id(auth.user, company_id)
    sheet_name, headers, rows = _collect_report_rows(
        db,
        report_type=report_type,
        actor=auth.user,
        company_id=scoped_co,
        warehouse_id=warehouse_id,
    )
    xlsx = build_xlsx_bytes(sheet_name=sheet_name, headers=headers, rows=rows)
    return Response(
        content=xlsx,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{report_type}.xlsx"'},
    )


# ─── Scheduled Reports (G-23 B) ───────────────────────────────────────────────

class ScheduleCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    name: str = Field(..., min_length=1, max_length=120)
    report_type: str
    frequency: str = Field(default="DAILY", pattern="^(DAILY|WEEKLY|MONTHLY)$")
    timezone: str = Field(default="UTC", max_length=64)
    filters: dict[str, Any] | None = None


class ScheduleUpdateIn(BaseModel):
    name: str | None = None
    frequency: str | None = Field(default=None, pattern="^(DAILY|WEEKLY|MONTHLY)$")
    is_active: bool | None = None


class ScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    owner_user_id: uuid.UUID
    name: str
    report_type: str
    frequency: str
    timezone: str
    is_active: bool
    last_run_at: datetime | None
    next_run_at: datetime | None


class ScheduleRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    schedule_id: uuid.UUID
    occurrence_key: str
    status: str
    file_name: str | None
    row_count: int | None
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


def _next_run(freq: str, tz_name: str) -> datetime:
    try:
        tz = ZoneInfo(tz_name)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid timezone '{tz_name}'.") from exc
    now_local = datetime.now(tz)
    delta = timedelta(days=1 if freq == "DAILY" else 7 if freq == "WEEKLY" else 30)
    return (now_local + delta).astimezone(timezone.utc)


@router.get("/schedules", response_model=list[ScheduleOut])
def list_schedules(
    company_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    stmt = select(ReportSchedule)
    if scoped_co is not None:
        stmt = stmt.where(ReportSchedule.company_id == scoped_co)
    return list(db.scalars(stmt.order_by(ReportSchedule.created_at.desc())).all())


@router.post("/schedules", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(
    payload: ScheduleCreateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    if payload.report_type not in SUPPORTED_EXPORTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported report type.")
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    sched = ReportSchedule(
        company_id=company_id,
        owner_user_id=auth.user.id,
        name=payload.name.strip(),
        report_type=payload.report_type,
        frequency=payload.frequency,
        timezone=payload.timezone,
        filters_json=json.dumps(payload.filters) if payload.filters else None,
        is_active=True,
        next_run_at=_next_run(payload.frequency, payload.timezone),
    )
    db.add(sched)
    db.commit()
    db.refresh(sched)
    return sched


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
def update_schedule(
    schedule_id: uuid.UUID,
    payload: ScheduleUpdateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(ReportSchedule).where(ReportSchedule.id == schedule_id)
    if scoped_co is not None:
        stmt = stmt.where(ReportSchedule.company_id == scoped_co)
    sched = db.execute(stmt).scalar_one_or_none()
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found.")
    if payload.name is not None:
        sched.name = payload.name.strip()
    if payload.frequency is not None:
        sched.frequency = payload.frequency
        sched.next_run_at = _next_run(payload.frequency, sched.timezone)
    if payload.is_active is not None:
        sched.is_active = payload.is_active
    db.add(sched)
    db.commit()
    db.refresh(sched)
    return sched


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    schedule_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(ReportSchedule).where(ReportSchedule.id == schedule_id)
    if scoped_co is not None:
        stmt = stmt.where(ReportSchedule.company_id == scoped_co)
    sched = db.execute(stmt).scalar_one_or_none()
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found.")
    db.delete(sched)
    db.commit()


@router.post("/schedules/{schedule_id}/run", response_model=ScheduleRunOut)
def run_schedule_now(
    schedule_id: uuid.UUID,
    occurrence_key: str | None = Query(default=None, max_length=80),
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(ReportSchedule).where(ReportSchedule.id == schedule_id)
    if scoped_co is not None:
        stmt = stmt.where(ReportSchedule.company_id == scoped_co)
    sched = db.execute(stmt).scalar_one_or_none()
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found.")

    owner = db.get(User, sched.owner_user_id)
    if owner is None or not owner.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Schedule owner no longer has access.")

    now = _utc_now()
    occ_key = occurrence_key or now.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    run = ReportScheduleRun(
        schedule_id=sched.id,
        company_id=sched.company_id,
        occurrence_key=occ_key,
        status="PENDING",
        started_at=now,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Schedule already executed for this occurrence.") from exc

    try:
        _, _, rows = _collect_report_rows(
            db,
            report_type=sched.report_type,
            actor=owner,
            company_id=sched.company_id,
        )
        run.status = "COMPLETED"
        run.file_name = f"{sched.report_type}-{now.strftime('%Y%m%d')}.xlsx"
        run.row_count = len(rows)
        run.completed_at = _utc_now()
        sched.last_run_at = run.completed_at
        sched.next_run_at = _next_run(sched.frequency, sched.timezone)
        db.add(sched)
    except Exception as exc:
        run.status = "FAILED"
        run.error_message = str(exc)[:500]
        run.completed_at = _utc_now()
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.get("/schedules/{schedule_id}/runs", response_model=list[ScheduleRunOut])
def list_schedule_runs(
    schedule_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, None)
    stmt = select(ReportSchedule).where(ReportSchedule.id == schedule_id)
    if scoped_co is not None:
        stmt = stmt.where(ReportSchedule.company_id == scoped_co)
    if db.execute(stmt).scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found.")
    return list(
        db.scalars(
            select(ReportScheduleRun)
            .where(ReportScheduleRun.schedule_id == schedule_id)
            .order_by(ReportScheduleRun.started_at.desc())
            .limit(50)
        ).all()
    )


def _deterministic_occurrence_key(freq: str, tz_name: str, now_utc: datetime) -> str:
    tz = ZoneInfo(tz_name)
    local_dt = now_utc.astimezone(tz)
    if freq == "DAILY":
        return f"DAILY:{local_dt.strftime('%Y-%m-%d')}"
    if freq == "WEEKLY":
        iso = local_dt.isocalendar()
        return f"WEEKLY:{iso.year}-W{iso.week:02d}"
    return f"MONTHLY:{local_dt.strftime('%Y-%m')}"


def execute_due_schedules(db: Session, *, now_utc: datetime | None = None) -> dict[str, int]:
    """Execute all active due schedules safely across concurrent Cloud Run instances.

    Uses a deterministic timezone-aware occurrence_key protected by the DB unique
    constraint ``uq_report_schedule_runs_occ`` so duplicate executions cannot occur.
    """
    now = now_utc or _utc_now()
    due_schedules = list(
        db.scalars(
            select(ReportSchedule).where(
                ReportSchedule.is_active.is_(True),
                ReportSchedule.next_run_at.is_not(None),
                ReportSchedule.next_run_at <= now,
            )
        ).all()
    )
    executed = 0
    skipped = 0
    failed = 0
    paused = 0

    for sched in due_schedules:
        owner = db.get(User, sched.owner_user_id)
        if owner is None or not owner.is_active:
            sched.is_active = False
            db.add(sched)
            db.commit()
            paused += 1
            continue

        occ_key = _deterministic_occurrence_key(sched.frequency, sched.timezone, now)
        run = ReportScheduleRun(
            schedule_id=sched.id,
            company_id=sched.company_id,
            occurrence_key=occ_key,
            status="PENDING",
            started_at=now,
        )
        db.add(run)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            skipped += 1
            continue

        try:
            _, _, rows = _collect_report_rows(
                db,
                report_type=sched.report_type,
                actor=owner,
                company_id=sched.company_id,
            )
            run.status = "COMPLETED"
            run.file_name = f"{sched.report_type}-{occ_key.replace(':', '-')}.xlsx"
            run.row_count = len(rows)
            run.completed_at = _utc_now()
            sched.last_run_at = run.completed_at
            sched.next_run_at = _next_run(sched.frequency, sched.timezone)
            db.add(sched)
            executed += 1
        except Exception as exc:
            run.status = "FAILED"
            run.error_message = str(exc)[:500]
            run.completed_at = _utc_now()
            failed += 1
        db.add(run)
        db.commit()

    return {"due": len(due_schedules), "executed": executed, "skipped": skipped, "failed": failed, "paused": paused}


@router.post("/schedules/dispatch-due")
def dispatch_due_schedules_endpoint(
    x_scheduler_token: str | None = Header(default=None, alias="X-Scheduler-Token"),
    db: Session = Depends(get_db),
):
    """Cloud Scheduler / cron trigger endpoint for automatic scheduled report execution.

    Requires ``X-Scheduler-Token`` matching ``REPORT_SCHEDULER_TOKEN`` env var.
    """
    expected = os.environ.get("REPORT_SCHEDULER_TOKEN", "")
    if not expected or not x_scheduler_token or not hmac.compare_digest(x_scheduler_token, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing scheduler token.")
    return execute_due_schedules(db)


# ─── Exchange Rates & Historical FX Conversion (G-23 C) ───────────────────────

class FxRateCreateIn(BaseModel):
    company_id: uuid.UUID | None = None
    base_currency: str = Field(..., min_length=3, max_length=3)
    quote_currency: str = Field(..., min_length=3, max_length=3)
    rate: Decimal = Field(..., gt=0)
    effective_date: date
    source: str = Field(default="MANUAL", max_length=80)


class FxRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    company_id: uuid.UUID
    base_currency: str
    quote_currency: str
    rate: Decimal
    effective_date: date
    source: str


@router.get("/fx-rates", response_model=list[FxRateOut])
def list_fx_rates(
    company_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    scoped_co = resolve_list_company_id(auth.user, company_id)
    stmt = select(ExchangeRate)
    if scoped_co is not None:
        stmt = stmt.where(ExchangeRate.company_id == scoped_co)
    return list(db.scalars(stmt.order_by(ExchangeRate.effective_date.desc())).all())


@router.post("/fx-rates", response_model=FxRateOut, status_code=status.HTTP_201_CREATED)
def create_fx_rate(
    payload: FxRateCreateIn,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    company_id = resolve_create_company_id(db, auth.user, payload.company_id)
    row = ExchangeRate(
        company_id=company_id,
        base_currency=payload.base_currency.upper(),
        quote_currency=payload.quote_currency.upper(),
        rate=payload.rate,
        effective_date=payload.effective_date,
        source=payload.source.strip().upper(),
        created_by_id=auth.user.id,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Exchange rate already exists for this currency pair and date.") from exc
    db.refresh(row)
    return row


@router.get("/fx-convert")
def convert_fx_amount(
    amount: Decimal = Query(..., ge=0),
    from_currency: str = Query(..., min_length=3, max_length=3),
    to_currency: str = Query(..., min_length=3, max_length=3),
    as_of_date: date = Query(...),
    company_id: uuid.UUID | None = Query(default=None),
    auth: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    """Historical FX conversion using exact/prior effective rate on ``as_of_date`` (never silently uses today)."""
    base = from_currency.upper()
    quote = to_currency.upper()
    if base == quote:
        return {
            "original_amount": f"{Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}",
            "original_currency": base,
            "converted_amount": f"{Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}",
            "target_currency": quote,
            "rate": "1.000000",
            "effective_date": str(as_of_date),
            "source": "IDENTITY",
        }
    scoped_co = resolve_list_company_id(auth.user, company_id)
    stmt = select(ExchangeRate).where(
        ExchangeRate.base_currency == base,
        ExchangeRate.quote_currency == quote,
        ExchangeRate.effective_date <= as_of_date,
    )
    if scoped_co is not None:
        stmt = stmt.where(ExchangeRate.company_id == scoped_co)
    rate_row = db.scalars(stmt.order_by(ExchangeRate.effective_date.desc()).limit(1)).first()
    if rate_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No exchange rate found for {base}/{quote} on or before {as_of_date}.",
        )
    converted = (Decimal(amount) * Decimal(rate_row.rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "original_amount": f"{Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}",
        "original_currency": base,
        "converted_amount": f"{converted:.2f}",
        "target_currency": quote,
        "rate": f"{Decimal(rate_row.rate):.6f}",
        "effective_date": str(rate_row.effective_date),
        "source": rate_row.source,
    }
