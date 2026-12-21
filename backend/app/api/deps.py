import uuid

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import verify_csrf_token
from app.db.session import get_db
from app.models import (
    CUSTOMER_READ_ROLES,
    CUSTOMER_WRITE_ROLES,
    INVENTORY_ADMIN_ROLES,
    INVENTORY_ADJUST_ROLES,
    INVENTORY_READ_ROLES,
    INVENTORY_SETTINGS_ROLES,
    MASTER_DATA_READ_ROLES,
    MASTER_DATA_ROLES,
    PO_ADMIN_ROLES,
    PO_CREATE_SUBMIT_ROLES,
    PO_READ_ROLES,
    PO_RECEIVE_ROLES,
    REPORT_READ_ROLES,
    SO_ADMIN_ROLES,
    SO_CREATE_SUBMIT_ROLES,
    SO_FULFIL_ROLES,
    SO_READ_ROLES,
    SUPERADMIN_ROLES,
    SUPPLIER_READ_ROLES,
    TRANSFER_ADMIN_ROLES,
    TRANSFER_CREATE_SUBMIT_ROLES,
    TRANSFER_EXECUTE_ROLES,
    TRANSFER_READ_ROLES,
    USER_MANAGER_ROLES,
    Company,
    User,
    UserRole,
)
from app.services.auth_service import AuthenticatedSession, get_active_session


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedSession:
    raw_token = request.cookies.get(settings.session_cookie_name)
    auth_session = get_active_session(db, raw_token)
    if auth_session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return auth_session


def verify_csrf_for_session(
    request: Request,
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    provided_csrf = request.headers.get("X-CSRF-Token")
    if not verify_csrf_token(provided_csrf, auth_session.session.csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
    return auth_session


def require_superadmin(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPERADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin access is required.",
        )
    return auth_session


def require_superadmin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPERADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin access is required.",
        )
    return auth_session


def require_master_data_admin(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required.",
        )
    return auth_session


def require_master_data_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required.",
        )
    return auth_session


def require_master_data_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in MASTER_DATA_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this resource.",
        )
    return auth_session


def require_supplier_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SUPPLIER_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view suppliers.",
        )
    return auth_session


def require_user_manager(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in USER_MANAGER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User management permission is required.",
        )
    return auth_session


def require_user_manager_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in USER_MANAGER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User management permission is required.",
        )
    return auth_session


def require_inventory_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in INVENTORY_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view inventory.",
        )
    return auth_session


def require_inventory_adjuster_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in INVENTORY_ADJUST_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to adjust inventory.",
        )
    return auth_session


def require_inventory_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in INVENTORY_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required for opening stock.",
        )
    return auth_session


def require_inventory_settings_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in INVENTORY_SETTINGS_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required to manage inventory settings.",
        )
    return auth_session


def require_po_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in PO_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view purchase orders.",
        )
    return auth_session


def require_po_creator_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in PO_CREATE_SUBMIT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to create, edit, or submit purchase orders.",
        )
    return auth_session


def require_po_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in PO_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required for this purchase order action.",
        )
    return auth_session


def require_po_receiver_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in PO_RECEIVE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to receive goods.",
        )
    return auth_session


def require_customer_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in CUSTOMER_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view customers.",
        )
    return auth_session


def require_customer_writer_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in CUSTOMER_WRITE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required to manage customers.",
        )
    return auth_session


def require_so_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SO_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view sales orders.",
        )
    return auth_session


def require_so_creator_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SO_CREATE_SUBMIT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to create, edit, or submit sales orders.",
        )
    return auth_session


def require_so_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SO_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required for this sales order action.",
        )
    return auth_session


def require_so_fulfiller_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in SO_FULFIL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to fulfil sales orders.",
        )
    return auth_session


def require_transfer_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in TRANSFER_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view stock transfers.",
        )
    return auth_session


def require_transfer_creator_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in TRANSFER_CREATE_SUBMIT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to create, edit, or submit stock transfers.",
        )
    return auth_session


def require_transfer_admin_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in TRANSFER_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin or Company Admin access is required for this transfer action.",
        )
    return auth_session


def require_transfer_executor_with_csrf(
    auth_session: AuthenticatedSession = Depends(verify_csrf_for_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in TRANSFER_EXECUTE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to dispatch or receive stock transfers.",
        )
    return auth_session


def require_report_reader(
    auth_session: AuthenticatedSession = Depends(get_current_session),
) -> AuthenticatedSession:
    if auth_session.user.role not in REPORT_READ_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view reports.",
        )
    return auth_session


def resolve_allowed_warehouse_ids(actor: User) -> list[uuid.UUID] | None:
    """Return assigned warehouse IDs for warehouse-scoped roles, or None for full company access."""
    if actor.role in {
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }:
        return list(actor.assigned_warehouse_ids)
    return None


def resolve_list_company_id(
    actor: User, requested_company_id: uuid.UUID | None
) -> uuid.UUID | None:
    if actor.role == UserRole.SUPERADMIN.value:
        return requested_company_id
    return actor.company_id


def resolve_target_company_id(actor: User) -> uuid.UUID | None:
    if actor.role == UserRole.SUPERADMIN.value:
        return None
    return actor.company_id


def resolve_create_company_id(
    db: Session, actor: User, requested_company_id: uuid.UUID | None
) -> uuid.UUID:
    if actor.role == UserRole.SUPERADMIN.value:
        if requested_company_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Company is required when creating records as Super Admin.",
            )
        company = db.scalar(select(Company).where(Company.id == requested_company_id))
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected company was not found.",
            )
        if not company.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot create records for a deactivated company.",
            )
        return requested_company_id

    if actor.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active company.",
        )
    return actor.company_id
