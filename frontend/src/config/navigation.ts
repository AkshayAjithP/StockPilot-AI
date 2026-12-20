import {
  ArrowLeftRight,
  BarChart3,
  Boxes,
  Building2,
  FolderKanban,
  LayoutDashboard,
  Package,
  Settings,
  ShoppingBag,
  ShoppingCart,
  Truck,
  Users,
  Warehouse,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  section: "Core" | "Operations" | "Administration";
  description: string;
  allowedRoles?: string[];
}

export const NAV_ITEMS: NavItem[] = [
  {
    id: "overview",
    label: "Overview",
    path: "/dashboard",
    icon: LayoutDashboard,
    section: "Core",
    description: "Workspace overview and platform status.",
  },
  {
    id: "products",
    label: "Products",
    path: "/dashboard/products",
    icon: Package,
    section: "Core",
    description: "Catalog management for SKUs, variants, and product specifications.",
    allowedRoles: ["superadmin", "company_admin", "warehouse_manager", "warehouse_staff"],
  },
  {
    id: "categories",
    label: "Categories",
    path: "/dashboard/categories",
    icon: FolderKanban,
    section: "Core",
    description: "Structured product taxonomy and grouping rules.",
    allowedRoles: ["superadmin", "company_admin", "warehouse_manager", "warehouse_staff"],
  },
  {
    id: "warehouses",
    label: "Warehouses",
    path: "/dashboard/warehouses",
    icon: Warehouse,
    section: "Core",
    description: "Multi-site warehouse locations, zones, and capacity configuration.",
    allowedRoles: ["superadmin", "company_admin", "warehouse_manager", "warehouse_staff"],
  },
  {
    id: "suppliers",
    label: "Suppliers",
    path: "/dashboard/suppliers",
    icon: Truck,
    section: "Core",
    description: "Vendor directory, lead times, and procurement contacts.",
    allowedRoles: ["superadmin", "company_admin", "warehouse_manager"],
  },
  {
    id: "inventory",
    label: "Inventory",
    path: "/dashboard/inventory",
    icon: Boxes,
    section: "Operations",
    description: "Real-time stock visibility across all warehouse locations.",
  },
  {
    id: "purchase-orders",
    label: "Purchase Orders",
    path: "/dashboard/purchase-orders",
    icon: ShoppingCart,
    section: "Operations",
    description: "Inbound procurement orders, receiving, and supplier fulfillment.",
  },
  {
    id: "sales-orders",
    label: "Sales Orders",
    path: "/dashboard/sales-orders",
    icon: ShoppingBag,
    section: "Operations",
    description: "Outbound customer orders, picking, packing, and dispatch.",
  },
  {
    id: "stock-transfers",
    label: "Stock Transfers",
    path: "/dashboard/stock-transfers",
    icon: ArrowLeftRight,
    section: "Operations",
    description: "Inter-warehouse stock movements and transfer tracking.",
  },
  {
    id: "reports",
    label: "Reports",
    path: "/dashboard/reports",
    icon: BarChart3,
    section: "Operations",
    description: "Inventory valuation, turnover, and operational reporting.",
  },
  {
    id: "companies",
    label: "Companies",
    path: "/dashboard/companies",
    icon: Building2,
    section: "Administration",
    description: "Manage tenant organizations, registration details, and company status.",
    allowedRoles: ["superadmin"],
  },
  {
    id: "user-management",
    label: "User Management",
    path: "/dashboard/user-management",
    icon: Users,
    section: "Administration",
    description: "Manage administrators, warehouse managers, and employee access.",
    allowedRoles: ["superadmin", "company_admin", "warehouse_manager"],
  },
  {
    id: "settings",
    label: "Settings",
    path: "/dashboard/settings",
    icon: Settings,
    section: "Administration",
    description: "Company profile, preferences, and security configuration.",
  },
];
