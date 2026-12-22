import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin,
    require_master_data_admin_with_csrf,
)
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models import UserRole
from app.schemas.settings import CompanySettingsOut, CompanySettingsUpdateIn
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession
from app.services.company_settings_service import (
    CompanySettingsError,
    get_company_settings,
    update_company_settings,
)

router = APIRouter(prefix="/settings", tags=["Company & System Settings"])


def _resolve_settings_company_id(
    actor_role: str,
    actor_company_id: uuid.UUID | None,
    requested_company_id: uuid.UUID | None,
) -> uuid.UUID:
    if actor_role == UserRole.SUPERADMIN.value:
        if requested_company_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="company_id is required for Super Admin settings requests.",
            )
        return requested_company_id

    if actor_company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active company.",
        )

    if requested_company_id is not None and requested_company_id != actor_company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access another company's settings.",
        )
    return actor_company_id


@router.get("/company", response_model=CompanySettingsOut)
def get_company_settings_endpoint(
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_master_data_admin),
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CompanySettingsOut:
    target_company_id = _resolve_settings_company_id(
        auth_session.user.role,
        auth_session.user.company_id,
        company_id,
    )
    try:
        return get_company_settings(db, company_id=target_company_id, app_settings=app_settings)
    except CompanySettingsError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/company/{company_id}", response_model=CompanySettingsOut)
def get_company_settings_by_id_endpoint(
    company_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_master_data_admin),
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CompanySettingsOut:
    target_company_id = _resolve_settings_company_id(
        auth_session.user.role,
        auth_session.user.company_id,
        company_id,
    )
    try:
        return get_company_settings(db, company_id=target_company_id, app_settings=app_settings)
    except CompanySettingsError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.put("/company", response_model=CompanySettingsOut)
def update_company_settings_endpoint(
    payload: CompanySettingsUpdateIn,
    company_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    app_settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CompanySettingsOut:
    requested = payload.company_id or company_id
    target_company_id = _resolve_settings_company_id(
        auth_session.user.role,
        auth_session.user.company_id,
        requested,
    )
    try:
        updated = update_company_settings(
            db,
            company_id=target_company_id,
            payload=payload,
            app_settings=app_settings,
        )
        record_audit_event_safe(
            db,
            action="settings.company.updated",
            entity_type="company_settings",
            entity_id=updated.company_id,
            entity_label=f"{updated.company_name} ({updated.company_code})",
            actor=auth_session.user,
            company_id=updated.company_id,
            company_name=updated.company_name,
            changes={
                "base_currency": updated.base_currency,
                "timezone": updated.timezone,
                "fiscal_year_start_month": updated.fiscal_year_start_month,
                "purchase_order_prefix": updated.purchase_order_prefix,
                "sales_order_prefix": updated.sales_order_prefix,
                "stock_transfer_prefix": updated.stock_transfer_prefix,
            },
        )
        return updated
    except CompanySettingsError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
