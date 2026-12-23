import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronDown, LogOut, UserCog } from "lucide-react";
import { useAuth } from "../../context/AuthContext";

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 0) return "U";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

const ROLE_LABELS: Record<string, string> = {
  superadmin: "Super admin",
  company_admin: "Company admin",
  warehouse_manager: "Warehouse manager",
  warehouse_staff: "Warehouse staff",
};

export function UserMenu() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  if (!user) return null;

  async function handleLogout() {
    setIsLoggingOut(true);
    try {
      await logout();
    } finally {
      setIsLoggingOut(false);
      setOpen(false);
    }
  }

  return (
    <div className="sp-user-menu" ref={menuRef}>
      <button
        type="button"
        className="sp-user-trigger"
        onClick={() => setOpen((prev) => !prev)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="User profile menu"
      >
        <span className="sp-avatar" aria-hidden="true">
          {getInitials(user.full_name)}
        </span>
        <span className="sp-user-meta">
          <span className="sp-user-name">{user.full_name}</span>
          <span className="sp-user-role">{ROLE_LABELS[user.role] ?? user.role}</span>
        </span>
        <ChevronDown className="sp-user-chevron" size={16} strokeWidth={1.75} aria-hidden="true" />
      </button>

      {open && (
        <div className="sp-user-dropdown" role="menu">
          <div className="sp-user-dropdown-header">
            <div className="sp-user-dropdown-name">{user.full_name}</div>
            <div className="sp-user-dropdown-email">{user.email}</div>
            <div className="sp-user-dropdown-company">{user.company?.name ?? "Platform Administration"}</div>
          </div>
          <button
            type="button"
            className="sp-dropdown-item"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              navigate("/dashboard/account-settings");
            }}
          >
            <UserCog size={16} aria-hidden="true" />
            <span>Account Settings</span>
          </button>
          <div className="sp-dropdown-divider" role="separator" />
          <button
            type="button"
            className="sp-dropdown-item"
            role="menuitem"
            onClick={handleLogout}
            disabled={isLoggingOut}
          >
            <LogOut size={16} aria-hidden="true" />
            <span>{isLoggingOut ? "Signing out…" : "Sign out"}</span>
          </button>
        </div>
      )}
    </div>
  );
}
