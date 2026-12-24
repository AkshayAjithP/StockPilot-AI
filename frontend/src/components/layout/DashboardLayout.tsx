import { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { NAV_ITEMS } from "../../config/navigation";
import { useAuth } from "../../context/AuthContext";
import { WarehouseProvider } from "../../context/WarehouseContext";
import { FloatingAiLauncher } from "./FloatingAiLauncher";
import { Sidebar } from "./Sidebar";
import { TopNav } from "./TopNav";

export function DashboardLayout() {
  const { user } = useAuth();
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const currentTitle =
    location.pathname === "/dashboard/account-settings"
      ? "Account Settings"
      : (NAV_ITEMS.find((item) => item.path === location.pathname)?.label ??
          NAV_ITEMS.find(
            (item) =>
              item.path !== "/dashboard" &&
              location.pathname.startsWith(`${item.path}/`)
          )?.label ??
          NAV_ITEMS[0].label);

  function handleToggleSidebar() {
    if (window.matchMedia("(max-width: 768px)").matches) {
      setMobileMenuOpen((prev) => !prev);
    } else {
      setSidebarCollapsed((prev) => !prev);
    }
  }

  return (
    <WarehouseProvider>
    <div className="sp-shell">
      <Sidebar
        collapsed={sidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        companyName={user?.company?.name ?? "Platform Administration"}
        userRole={user?.role}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="sp-shell-main">
        <TopNav
          currentTitle={currentTitle}
          onToggleSidebar={handleToggleSidebar}
        />
        <main className="sp-content">
          <Outlet />
        </main>
      </div>

      <FloatingAiLauncher hidden={mobileMenuOpen} />
    </div>
    </WarehouseProvider>
  );
}
