import { Bell, Menu, Warehouse } from "lucide-react";
import { UserMenu } from "./UserMenu";

interface TopNavProps {
  currentTitle: string;
  onToggleSidebar: () => void;
}

export function TopNav({ currentTitle, onToggleSidebar }: TopNavProps) {
  return (
    <header className="sp-topnav">
      <div className="sp-topnav-left">
        <button
          type="button"
          className="sp-icon-btn"
          onClick={onToggleSidebar}
          aria-label="Toggle sidebar navigation"
        >
          <Menu size={20} />
        </button>

        <nav className="sp-breadcrumb" aria-label="Breadcrumb">
          <span className="sp-breadcrumb-root">StockPilot AI</span>
          <span className="sp-breadcrumb-sep" aria-hidden="true">/</span>
          <span className="sp-breadcrumb-current">{currentTitle}</span>
        </nav>
      </div>

      <div className="sp-topnav-right">
        <div className="sp-warehouse-pill" title="Warehouse selector will be available in an upcoming milestone">
          <Warehouse size={14} aria-hidden="true" />
          <span>All Warehouses</span>
        </div>

        <button
          type="button"
          className="sp-icon-btn"
          aria-label="Notifications (coming soon)"
          title="Notifications will be available in an upcoming milestone"
        >
          <Bell size={18} />
        </button>

        <UserMenu />
      </div>
    </header>
  );
}
