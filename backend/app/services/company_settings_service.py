from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Company, CompanySettings, Warehouse
from app.schemas.settings import (
    ActiveSecurityPolicyOut,
    CompanySettingsOut,
    CompanySettingsUpdateIn,
    DefaultWarehouseSummaryOut,
)


class CompanySettingsError(Exception):
    status_code: int = 400

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code


@dataclass(frozen=True)
class EffectiveCompanyDefaults:
    base_currency: str = "INR"
    purchase_order_prefix: str = "PO"
    sales_order_prefix: str = "SO"
    stock_transfer_prefix: str = "TR"
    default_warehouse_id: uuid.UUID | None = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _build_security_policy(app_settings: Settings) -> ActiveSecurityPolicyOut:
    return ActiveSecurityPolicyOut(
        session_ttl_hours=app_settings.session_ttl_hours,
        remember_me_ttl_days=app_settings.remember_me_ttl_days,
        login_max_failed_attempts=app_settings.login_max_failed_attempts,
        login_account_lockout_minutes=app_settings.login_account_lockout_minutes,
        login_ip_max_failed_attempts=app_settings.login_ip_max_failed_attempts,
        login_ip_window_minutes=app_settings.login_ip_window_minutes,
    )


def get_effective_company_defaults(db: Session, company_id: uuid.UUID) -> EffectiveCompanyDefaults:
    """Return persisted defaults for a company, or safe built-in defaults if unconfigured."""
    row = db.execute(
        select(CompanySettings).where(CompanySettings.company_id == company_id)
    ).scalar_one_or_none()
    if row is None:
        return EffectiveCompanyDefaults()
    return EffectiveCompanyDefaults(
        base_currency=row.base_currency or "INR",
        purchase_order_prefix=row.purchase_order_prefix or "PO",
        sales_order_prefix=row.sales_order_prefix or "SO",
        stock_transfer_prefix=row.stock_transfer_prefix or "TR",
        default_warehouse_id=row.default_warehouse_id,
    )


def _to_out(
    db: Session,
    company: Company,
    row: CompanySettings | None,
    app_settings: Settings,
) -> CompanySettingsOut:
    default_wh = None
    default_wh_id = row.default_warehouse_id if row is not None else None
    if default_wh_id is not None:
        wh = db.execute(
            select(Warehouse).where(
                Warehouse.id == default_wh_id,
                Warehouse.company_id == company.id,
            )
        ).scalar_one_or_none()
        if wh is not None:
            default_wh = DefaultWarehouseSummaryOut.model_validate(wh)

    return CompanySettingsOut(
        company_id=company.id,
        company_code=company.code,
        company_name=company.name,
        base_currency=row.base_currency if row is not None else "INR",
        timezone=row.timezone if row is not None else "UTC",
        fiscal_year_start_month=row.fiscal_year_start_month if row is not None else 4,
        default_warehouse_id=default_wh_id,
        default_warehouse=default_wh,
        negative_stock_policy=row.negative_stock_policy if row is not None else "BLOCK",
        purchase_order_prefix=row.purchase_order_prefix if row is not None else "PO",
        sales_order_prefix=row.sales_order_prefix if row is not None else "SO",
        stock_transfer_prefix=row.stock_transfer_prefix if row is not None else "TR",
        security_policy=_build_security_policy(app_settings),
        created_at=row.created_at if row is not None else None,
        updated_at=row.updated_at if row is not None else None,
    )


def get_company_settings(
    db: Session,
    *,
    company_id: uuid.UUID,
    app_settings: Settings,
) -> CompanySettingsOut:
    company = db.execute(select(Company).where(Company.id == company_id)).scalar_one_or_none()
    if company is None:
        raise CompanySettingsError("Company not found.", status_code=404)

    row = db.execute(
        select(CompanySettings).where(CompanySettings.company_id == company_id)
    ).scalar_one_or_none()
    return _to_out(db, company, row, app_settings)


def update_company_settings(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: CompanySettingsUpdateIn,
    app_settings: Settings,
) -> CompanySettingsOut:
    company = db.execute(select(Company).where(Company.id == company_id)).scalar_one_or_none()
    if company is None:
        raise CompanySettingsError("Company not found.", status_code=404)

    if payload.default_warehouse_id is not None:
        wh = db.execute(
            select(Warehouse).where(
                Warehouse.id == payload.default_warehouse_id,
                Warehouse.company_id == company_id,
            )
        ).scalar_one_or_none()
        if wh is None:
            raise CompanySettingsError(
                "Default warehouse must belong to the selected company.",
                status_code=422,
            )
        if not wh.is_active:
            raise CompanySettingsError(
                "Default warehouse must be active.",
                status_code=422,
            )

    now = _utc_now()
    values = {
        "id": uuid.uuid4(),
        "company_id": company_id,
        "base_currency": "INR",
        "timezone": "UTC",
        "fiscal_year_start_month": 4,
        "default_warehouse_id": None,
        "negative_stock_policy": "BLOCK",
        "purchase_order_prefix": "PO",
        "sales_order_prefix": "SO",
        "stock_transfer_prefix": "TR",
        "created_at": now,
        "updated_at": now,
    }
    if _is_postgres(db):
        db.execute(
            pg_insert(CompanySettings)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["company_id"])
        )
    else:
        db.execute(
            sqlite_insert(CompanySettings)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["company_id"])
        )
    db.flush()

    lock_stmt = select(CompanySettings).where(CompanySettings.company_id == company_id)
    if _is_postgres(db):
        lock_stmt = lock_stmt.with_for_update()
    row = db.execute(lock_stmt).scalar_one()

    row.base_currency = payload.base_currency
    row.timezone = payload.timezone
    row.fiscal_year_start_month = payload.fiscal_year_start_month
    row.default_warehouse_id = payload.default_warehouse_id
    row.negative_stock_policy = payload.negative_stock_policy
    row.purchase_order_prefix = payload.purchase_order_prefix
    row.sales_order_prefix = payload.sales_order_prefix
    row.stock_transfer_prefix = payload.stock_transfer_prefix
    row.updated_at = now

    db.commit()
    db.refresh(row)
    return _to_out(db, company, row, app_settings)
