import { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { NAV_ITEMS } from "../../config/navigation";
import { useAuth } from "../../context/AuthContext";
import { Sidebar } from "./Sidebar";
import { TopNav } from "./TopNav";

export function DashboardLayout() {
  const { user } = useAuth();
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const activeItem =
    NAV_ITEMS.find((item) => item.path === location.pathname) ?? NAV_ITEMS[0];

  function handleToggleSidebar() {
    if (window.matchMedia("(max-width: 768px)").matches) {
      setMobileMenuOpen((prev) => !prev);
    } else {
      setSidebarCollapsed((prev) => !prev);
    }
  }

  return (
    <div className="sp-shell">
      <Sidebar
        collapsed={sidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        companyName={user?.company.name ?? "StockPilot AI"}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="sp-shell-main">
        <TopNav
          currentTitle={activeItem.label}
          onToggleSidebar={handleToggleSidebar}
        />
        <main className="sp-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
