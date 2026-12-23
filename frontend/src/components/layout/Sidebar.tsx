import { NavLink } from "react-router-dom";
import { X } from "lucide-react";
import { NAV_ITEMS } from "../../config/navigation";
import { BrandMark } from "../ui/BrandMark";

interface SidebarProps {
  collapsed: boolean;
  mobileOpen: boolean;
  companyName: string;
  userRole?: string;
  onCloseMobile: () => void;
}

/** Display grouping only. Routes and role access stay in config/navigation.ts. */
const GROUPS: { label: string | null; ids: string[] }[] = [
  { label: null, ids: ["overview"] },
  { label: "Stock", ids: ["inventory", "tracking", "locations", "stock-transfers", "valuation"] },
  { label: "Orders", ids: ["purchase-orders", "sales-orders", "returns"] },
  { label: "Catalogue", ids: ["products", "categories", "warehouses", "imports"] },
  { label: "Partners", ids: ["suppliers", "supplier-catalogue", "customers"] },
  { label: "Insight", ids: ["reports"] },
  { label: "Administration", ids: ["companies", "user-management", "audit-logs", "settings"] },
];

const GROUPED_IDS = new Set(GROUPS.flatMap((group) => group.ids));

const NAV_GROUPS = GROUPS.map(({ label, ids }) => ({
  label,
  items: [
    ...ids.flatMap((id) => NAV_ITEMS.filter((item) => item.id === id)),
    // Any item without a group still appears, under Administration
    ...(label === "Administration" ? NAV_ITEMS.filter((item) => !GROUPED_IDS.has(item.id)) : []),
  ],
}));

export function Sidebar({
  collapsed,
  mobileOpen,
  companyName,
  userRole,
  onCloseMobile,
}: SidebarProps) {
  const sidebarClasses = [
    "sp-sidebar",
    collapsed ? "is-collapsed" : "",
    mobileOpen ? "is-mobile-open" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <>
      <div
        className={`sp-sidebar-backdrop ${mobileOpen ? "is-open" : ""}`}
        onClick={onCloseMobile}
        aria-hidden="true"
      />
      <aside className={sidebarClasses} aria-label="Main navigation">
        <div className="sp-sidebar-header">
          <BrandMark compact={collapsed && !mobileOpen} />
          <button
            type="button"
            className="sp-sidebar-close"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>

        <nav className="sp-sidebar-nav">
          {NAV_GROUPS.map((group) => {
            const items = group.items.filter(
              (item) => !item.allowedRoles || !userRole || item.allowedRoles.includes(userRole)
            );
            if (items.length === 0) {
              return null;
            }
            return (
              <div key={group.label ?? "top"} className="sp-nav-group">
                {group.label && (!collapsed || mobileOpen) && (
                  <div className="sp-nav-section-label">{group.label}</div>
                )}
                {items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.id}
                      to={item.path}
                      end={item.path === "/dashboard"}
                      title={collapsed && !mobileOpen ? item.label : undefined}
                      onClick={onCloseMobile}
                      className={({ isActive }) =>
                        `sp-nav-item ${isActive ? "is-active" : ""}`
                      }
                    >
                      <Icon className="sp-nav-icon" aria-hidden="true" />
                      {(!collapsed || mobileOpen) && <span>{item.label}</span>}
                    </NavLink>
                  );
                })}
              </div>
            );
          })}
        </nav>

        {(!collapsed || mobileOpen) && (
          <div className="sp-sidebar-footer" title={companyName}>
            {companyName}
          </div>
        )}
      </aside>
    </>
  );
}
