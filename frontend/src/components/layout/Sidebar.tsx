import { NavLink } from "react-router-dom";
import { X } from "lucide-react";
import { NAV_ITEMS, type NavItem } from "../../config/navigation";
import { BrandMark } from "../ui/BrandMark";

interface SidebarProps {
  collapsed: boolean;
  mobileOpen: boolean;
  companyName: string;
  userRole?: string;
  onCloseMobile: () => void;
}

const SECTIONS: NavItem["section"][] = ["Core", "Operations", "Administration"];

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
            <X size={18} />
          </button>
        </div>

        <nav className="sp-sidebar-nav">
          {SECTIONS.map((section) => {
            const items = NAV_ITEMS.filter(
              (item) =>
                item.section === section &&
                (!item.allowedRoles || !userRole || item.allowedRoles.includes(userRole))
            );
            if (items.length === 0) {
              return null;
            }
            return (
              <div key={section}>
                {(!collapsed || mobileOpen) && (
                  <div className="sp-nav-section-label">{section}</div>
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
