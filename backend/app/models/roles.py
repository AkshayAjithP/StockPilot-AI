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
