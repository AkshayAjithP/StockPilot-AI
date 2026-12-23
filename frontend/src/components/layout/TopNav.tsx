import { Menu } from "lucide-react";
import { GlobalSearchModal } from "./GlobalSearchModal";
import { GlobalWarehouseSwitcher } from "./GlobalWarehouseSwitcher";
import { NotificationBell } from "./NotificationBell";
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
          <Menu size={20} strokeWidth={1.75} aria-hidden="true" />
        </button>

        <nav className="sp-breadcrumb" aria-label="Breadcrumb">
          <span className="sp-breadcrumb-root">StockPilot AI</span>
          <span className="sp-breadcrumb-sep" aria-hidden="true">/</span>
          <span className="sp-breadcrumb-current">{currentTitle}</span>
        </nav>
      </div>

      <GlobalWarehouseSwitcher />

      <div className="sp-topnav-right">
        <GlobalSearchModal />
        <NotificationBell />
        <UserMenu />
      </div>
    </header>
  );
}
