from enum import Enum


class UserRole(str, Enum):
    """Supported application roles (extensible for future RBAC roles)."""

    SUPERADMIN = "superadmin"
    USER = "user"


SUPERADMIN_ROLES: frozenset[str] = frozenset({UserRole.SUPERADMIN.value})
