from enum import Enum


class UserRole(str, Enum):
    """Official StockPilot AI RBAC roles."""

    SUPERADMIN = "superadmin"
    COMPANY_ADMIN = "company_admin"
    WAREHOUSE_MANAGER = "warehouse_manager"
    WAREHOUSE_STAFF = "warehouse_staff"


SUPERADMIN_ROLES: frozenset[str] = frozenset({UserRole.SUPERADMIN.value})
MASTER_DATA_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
MASTER_DATA_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
SUPPLIER_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
USER_MANAGER_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
INVENTORY_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
INVENTORY_ADJUST_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
INVENTORY_ADMIN_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
INVENTORY_SETTINGS_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
PO_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
PO_CREATE_SUBMIT_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
PO_ADMIN_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
PO_RECEIVE_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
CUSTOMER_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
CUSTOMER_WRITE_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
SO_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
SO_CREATE_SUBMIT_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
SO_ADMIN_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
SO_FULFIL_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
TRANSFER_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
TRANSFER_CREATE_SUBMIT_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
    }
)
TRANSFER_ADMIN_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
    }
)
TRANSFER_EXECUTE_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
REPORT_READ_ROLES: frozenset[str] = frozenset(
    {
        UserRole.SUPERADMIN.value,
        UserRole.COMPANY_ADMIN.value,
        UserRole.WAREHOUSE_MANAGER.value,
        UserRole.WAREHOUSE_STAFF.value,
    }
)
