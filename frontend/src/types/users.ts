export type UserRole =
  | "superadmin"
  | "company_admin"
  | "warehouse_manager"
  | "warehouse_staff";

export interface RoleMetadata {
  value: UserRole;
  label: string;
  description: string;
  requiresCompany: boolean;
  warehouseMode: "none" | "multiple" | "single";
}

export const ROLE_METADATA: Record<UserRole, RoleMetadata> = {
  superadmin: {
    value: "superadmin",
    label: "Super Admin",
    description:
      "Platform-wide access across all companies and warehouses. Can create Company Admins and manage all users.",
    requiresCompany: true,
    warehouseMode: "none",
  },
  company_admin: {
    value: "company_admin",
    label: "Company Admin",
    description:
      "Belongs to one company with automatic access to all its warehouses. Can manage Warehouse Managers and Staff.",
    requiresCompany: true,
    warehouseMode: "none",
  },
  warehouse_manager: {
    value: "warehouse_manager",
    label: "Warehouse Manager",
    description:
      "Assigned to one or more warehouses in their company. Can manage Warehouse Staff within their assigned warehouses.",
    requiresCompany: true,
    warehouseMode: "multiple",
  },
  warehouse_staff: {
    value: "warehouse_staff",
    label: "Warehouse Staff",
    description:
      "Belongs to one company and must be assigned to exactly one warehouse. Cannot manage user accounts.",
    requiresCompany: true,
    warehouseMode: "single",
  },
};

export function formatRoleLabel(role: string): string {
  if (role in ROLE_METADATA) {
    return ROLE_METADATA[role as UserRole].label;
  }
  if (role === "user") {
    return "Legacy User";
  }
  return role;
}

export interface CompanySummary {
  id: string;
  name: string;
  code: string | null;
  is_active: boolean;
}

export interface WarehouseSummary {
  id: string;
  company_id: string;
  name: string;
  code: string;
  is_active: boolean;
}

export interface ManagedUser {
  id: string;
  company_id: string | null;
  full_name: string;
  email: string;
  role: UserRole | string;
  is_active: boolean;
  created_at: string;
  company: CompanySummary | null;
  assigned_warehouse_ids: string[];
  assigned_warehouses: WarehouseSummary[];
}

export interface UserManagementMetadata {
  creatable_roles: UserRole[];
  companies: CompanySummary[];
  warehouses: WarehouseSummary[];
}

export interface ListUsersParams {
  search?: string;
  role?: string;
  company_id?: string;
  is_active?: string;
}

export interface CreateUserPayload {
  full_name: string;
  email: string;
  password: string;
  role: UserRole;
  company_id?: string | null;
  warehouse_ids: string[];
  is_active: boolean;
}

export interface UpdateUserPayload {
  full_name: string;
  email: string;
  role: UserRole;
  company_id?: string | null;
  warehouse_ids: string[];
  is_active: boolean;
}

export interface UpdateUserStatusPayload {
  is_active: boolean;
}
