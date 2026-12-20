import { Info } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export function DashboardOverviewPage() {
  const { user } = useAuth();

  return (
    <div>
      <div className="sp-page-header">
        <h1 className="sp-page-title">
          Welcome, {user?.full_name ?? "Administrator"}
        </h1>
        <p className="sp-page-subtitle">
          {user?.company?.name ?? "StockPilot AI"} &middot; Enterprise inventory workspace
        </p>
      </div>

      <section className="sp-card sp-welcome-card" aria-label="Workspace introduction">
        <span className="sp-welcome-badge">Milestone 1 &middot; Foundation Ready</span>

        <h2 className="sp-welcome-title">Welcome to StockPilot AI</h2>

        <p className="sp-welcome-text">
          StockPilot AI is your centralized enterprise platform for managing products,
          multiple warehouses, suppliers, purchase and sales orders, stock transfers,
          and operational reporting. Your authenticated session and core application
          shell are active and ready for upcoming modules.
        </p>

        <div className="sp-alert sp-alert-info" role="note">
          <Info size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
          <span>
            Inventory modules will become available here as the application develops.
            Use the navigation sidebar to preview planned sections.
          </span>
        </div>

        <div className="sp-info-grid">
          <div className="sp-info-tile">
            <div className="sp-info-tile-label">Organization</div>
            <div className="sp-info-tile-value">{user?.company?.name ?? "Platform Administration"}</div>
          </div>
          <div className="sp-info-tile">
            <div className="sp-info-tile-label">Signed-in Role</div>
            <div className="sp-info-tile-value" style={{ textTransform: "capitalize" }}>
              {user?.role ?? "—"}
            </div>
          </div>
          <div className="sp-info-tile">
            <div className="sp-info-tile-label">Warehouse Context</div>
            <div className="sp-info-tile-value">All Warehouses (Placeholder)</div>
          </div>
        </div>
      </section>
    </div>
  );
}
