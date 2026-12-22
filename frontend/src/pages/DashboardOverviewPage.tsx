import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeftRight,
  Boxes,
  Calendar,
  Package,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  Warehouse as WarehouseIcon,
} from "lucide-react";
import { listCompaniesRequest } from "../api/companies";
import { ApiError } from "../api/client";
import { reportsApi } from "../api/reports";
import { listWarehousesRequest } from "../api/warehouses";
import {
  ActivityBarChart,
  HorizontalBarChart,
  MovementTrendChart,
} from "../components/charts/ReportCharts";
import { Button, Skeleton, StatCard, StatusBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useWarehouseContext } from "../context/WarehouseContext";
import type { ManagedCompany } from "../types/companies";
import type { OverviewReport } from "../types/reports";
import type { Warehouse } from "../types/warehouses";

type DashboardDatePreset = "today" | "last_7_days" | "last_30_days" | "custom";

function formatLocalIsoDate(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function getPresetRange(preset: Exclude<DashboardDatePreset, "custom">): {
  date_from: string;
  date_to: string;
} {
  const today = new Date();
  const to = formatLocalIsoDate(today);
  if (preset === "today") {
    return { date_from: to, date_to: to };
  }
  const fromDate = new Date(today);
  fromDate.setDate(today.getDate() - (preset === "last_7_days" ? 6 : 29));
  return { date_from: formatLocalIsoDate(fromDate), date_to: to };
}

function fmtQty(value: string | number | null | undefined): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return "0";
  return num.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function fmtCount(value: number | null | undefined): string {
  return Number(value ?? 0).toLocaleString();
}

export function DashboardOverviewPage() {
  const { user } = useAuth();
  const {
    selectedCompanyId: globalCompanyId,
    selectedWarehouseId: globalWarehouseId,
  } = useWarehouseContext();
  const isSuperAdmin = user?.role === "superadmin";

  const initialRange = useMemo(() => getPresetRange("last_30_days"), []);
  const [datePreset, setDatePreset] = useState<DashboardDatePreset>("last_30_days");
  const [dateFrom, setDateFrom] = useState(initialRange.date_from);
  const [dateTo, setDateTo] = useState(initialRange.date_to);
  const [dateError, setDateError] = useState<string | null>(null);

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [selectedWarehouseId, setSelectedWarehouseId] = useState("");

  useEffect(() => {
    if (isSuperAdmin && globalCompanyId) {
      setSelectedCompanyId(globalCompanyId);
    }
  }, [isSuperAdmin, globalCompanyId]);

  useEffect(() => {
    setSelectedWarehouseId(globalWarehouseId);
  }, [globalWarehouseId]);

  const [overview, setOverview] = useState<OverviewReport | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Load company options for Super Admin only
  useEffect(() => {
    if (!isSuperAdmin) return;
    let active = true;
    listCompaniesRequest({ is_active: "active" })
      .then((list) => {
        if (active) setCompanies(Array.isArray(list) ? list : []);
      })
      .catch(() => {
        if (active) setCompanies([]);
      });
    return () => {
      active = false;
    };
  }, [isSuperAdmin]);

  // Load warehouse options scoped by backend RBAC (and selected company for Super Admin)
  useEffect(() => {
    let active = true;
    listWarehousesRequest(
      isSuperAdmin && selectedCompanyId ? selectedCompanyId : undefined
    )
      .then((list) => {
        if (!active) return;
        const safeList = Array.isArray(list) ? list.filter((w) => w.is_active !== false) : [];
        setWarehouses(safeList);
        if (
          selectedWarehouseId &&
          !safeList.some((w) => w.id === selectedWarehouseId)
        ) {
          setSelectedWarehouseId("");
        }
      })
      .catch(() => {
        if (active) setWarehouses([]);
      });
    return () => {
      active = false;
    };
  }, [isSuperAdmin, selectedCompanyId, selectedWarehouseId]);

  const fetchOverview = useCallback(async () => {
    if (dateFrom && dateTo && dateFrom > dateTo) {
      setDateError("Start date cannot be after end date.");
      return;
    }
    setDateError(null);
    setIsLoading(true);
    setError(null);

    try {
      const data = await reportsApi.getOverview({
        company_id: isSuperAdmin && selectedCompanyId ? selectedCompanyId : undefined,
        warehouse_id: selectedWarehouseId || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setOverview(data);
    } catch (err: unknown) {
      setOverview(null);
      if (err instanceof ApiError) {
        setError(err.message || "Unable to load dashboard metrics.");
      } else {
        setError("Unable to load dashboard metrics. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }, [dateFrom, dateTo, isSuperAdmin, selectedCompanyId, selectedWarehouseId]);

  useEffect(() => {
    void fetchOverview();
  }, [fetchOverview]);

  function handlePresetChange(preset: DashboardDatePreset) {
    setDatePreset(preset);
    if (preset !== "custom") {
      const next = getPresetRange(preset);
      setDateFrom(next.date_from);
      setDateTo(next.date_to);
      setDateError(null);
    }
  }

  const warehouseDistribution = overview?.warehouse_distribution ?? [];
  const lowStockProducts = overview?.low_stock_products ?? [];
  const stockMovements = overview?.stock_movements_over_time ?? [];
  const purchaseActivity = overview?.purchase_activity_over_time ?? [];
  const salesActivity = overview?.sales_activity_over_time ?? [];
  const topPurchased = overview?.top_purchased_products ?? [];
  const topSold = overview?.top_fulfilled_sales_products ?? [];

  const isEmptyWorkspace =
    !isLoading &&
    !error &&
    overview !== null &&
    overview.total_products === 0 &&
    overview.total_warehouses === 0 &&
    Number(overview.total_on_hand_qty || 0) === 0 &&
    overview.open_purchase_orders === 0 &&
    overview.outstanding_sales_orders === 0 &&
    overview.transfers_in_transit_count === 0;

  const generatedLabel = useMemo(() => {
    if (!overview?.generated_at) return null;
    const d = new Date(overview.generated_at);
    if (Number.isNaN(d.getTime())) return null;
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }, [overview?.generated_at]);

  const roleLabel = useMemo(() => {
    const raw = user?.role ?? "";
    if (!raw) return "User";
    return raw
      .split("_")
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }, [user?.role]);

  const warehouseBarItems = useMemo(
    () =>
      warehouseDistribution.slice(0, 8).map((w) => ({
        label: w.warehouse_name,
        sublabel: w.warehouse_code,
        value: Number(w.on_hand_qty || 0),
        displayValue: `${fmtQty(w.on_hand_qty)} on hand`,
      })),
    [warehouseDistribution]
  );

  const topPurchasedItems = useMemo(
    () =>
      topPurchased.slice(0, 6).map((p) => ({
        label: p.product_name,
        sublabel: p.sku,
        value: Number(p.quantity || 0),
        displayValue: `${fmtQty(p.quantity)} ${p.unit_of_measure}`,
      })),
    [topPurchased]
  );

  const topSoldItems = useMemo(
    () =>
      topSold.slice(0, 6).map((p) => ({
        label: p.product_name,
        sublabel: p.sku,
        value: Number(p.quantity || 0),
        displayValue: `${fmtQty(p.quantity)} ${p.unit_of_measure}`,
      })),
    [topSold]
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-5)" }}>
      {/* Header */}
      <div
        className="sp-page-header"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: "var(--space-4)",
          flexWrap: "wrap",
          marginBottom: 0,
        }}
      >
        <div>
          <h1 className="sp-page-title">
            Welcome, {user?.full_name ?? "Administrator"}
          </h1>
          <p className="sp-page-subtitle">
            {user?.company?.name ?? "Platform Administration"} &middot; {roleLabel}
            {generatedLabel ? ` \u00b7 Updated ${generatedLabel}` : ""}
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Link to="/dashboard/reports" className="sp-btn sp-btn-secondary">
            View Full Reports
          </Link>
          <Button
            variant="secondary"
            onClick={() => void fetchOverview()}
            disabled={isLoading}
            aria-label="Refresh dashboard"
          >
            <RefreshCw size={15} className={isLoading ? "sp-spin" : ""} aria-hidden="true" />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      {/* Filter Bar */}
      <section
        aria-label="Dashboard filters"
        className="sp-overview-filters"
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "var(--space-3)",
            alignItems: "flex-end",
          }}
        >
          <div className="sp-field" style={{ minWidth: 160, margin: 0 }}>
            <label htmlFor="overview-date-preset" className="sp-label">
              <Calendar size={13} style={{ display: "inline", marginRight: 5, verticalAlign: "-2px" }} aria-hidden="true" />
              Activity period
            </label>
            <select
              id="overview-date-preset"
              className="sp-input"
              value={datePreset}
              onChange={(e) => handlePresetChange(e.target.value as DashboardDatePreset)}
            >
              <option value="today">Today</option>
              <option value="last_7_days">Last 7 days</option>
              <option value="last_30_days">Last 30 days</option>
              <option value="custom">Custom range</option>
            </select>
          </div>

          {datePreset === "custom" && (
            <>
              <div className="sp-field" style={{ minWidth: 150, margin: 0 }}>
                <label htmlFor="overview-date-from" className="sp-label">
                  From
                </label>
                <input
                  id="overview-date-from"
                  type="date"
                  className="sp-input"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                />
              </div>
              <div className="sp-field" style={{ minWidth: 150, margin: 0 }}>
                <label htmlFor="overview-date-to" className="sp-label">
                  To
                </label>
                <input
                  id="overview-date-to"
                  type="date"
                  className="sp-input"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                />
              </div>
            </>
          )}

          {isSuperAdmin && (
            <div className="sp-field" style={{ minWidth: 200, margin: 0 }}>
              <label htmlFor="overview-company" className="sp-label">
                Company
              </label>
              <select
                id="overview-company"
                className="sp-input"
                value={selectedCompanyId}
                onChange={(e) => {
                  setSelectedCompanyId(e.target.value);
                  setSelectedWarehouseId("");
                }}
              >
                <option value="">All active companies</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="sp-field" style={{ minWidth: 200, margin: 0 }}>
            <label htmlFor="overview-warehouse" className="sp-label">
              Warehouse
            </label>
            <select
              id="overview-warehouse"
              className="sp-input"
              value={selectedWarehouseId}
              onChange={(e) => setSelectedWarehouseId(e.target.value)}
              disabled={warehouses.length === 0}
            >
              <option value="">
                {warehouses.length === 1 ? warehouses[0].name : "All permitted warehouses"}
              </option>
              {warehouses.length > 1 &&
                warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.code})
                  </option>
                ))}
            </select>
          </div>
        </div>

        <p style={{ margin: 0, fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
          Date filters apply to activity charts and top products ({dateFrom} to {dateTo}).
          Stock balances, open orders, and in-transit transfers reflect live current state.
        </p>

        {dateError && (
          <div className="sp-alert sp-alert-danger" role="alert">
            <AlertCircle size={16} aria-hidden="true" />
            <span>{dateError}</span>
          </div>
        )}
      </section>

      {/* Error State */}
      {error && !isLoading && (
        <div className="sp-alert sp-alert-danger" role="alert" style={{ alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "var(--space-3)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
            <AlertCircle size={18} aria-hidden="true" />
            <span>{error}</span>
          </div>
          <Button variant="secondary" onClick={() => void fetchOverview()}>
            Try again
          </Button>
        </div>
      )}

      {/* Empty State */}
      {isEmptyWorkspace ? (
        <section
          className="sp-card"
          aria-label="No operational data yet"
          style={{
            padding: "var(--space-6)",
            textAlign: "center",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: "var(--space-3)",
          }}
        >
          <Boxes size={36} color="var(--color-text-muted)" aria-hidden="true" />
          <h2 style={{ margin: 0, fontSize: "var(--text-lg)", fontWeight: 600 }}>
            No operational data yet
          </h2>
          <p style={{ margin: 0, maxWidth: 520, color: "var(--color-text-secondary)", fontSize: "var(--text-sm)" }}>
            Once warehouses, products, and stock transactions are configured for this workspace,
            live KPIs, stock trends, and alerts will appear here automatically.
          </p>
          <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap", justifyContent: "center", marginTop: "var(--space-2)" }}>
            {isSuperAdmin && (
              <Link to="/dashboard/companies" className="sp-btn sp-btn-secondary">
                Manage Companies
              </Link>
            )}
            <Link to="/dashboard/warehouses" className="sp-btn sp-btn-secondary">
              Set up Warehouses
            </Link>
            <Link to="/dashboard/products" className="sp-btn sp-btn-primary">
              Add Products
            </Link>
          </div>
        </section>
      ) : (
        <>
          {/* Primary Executive KPI Grid */}
          <section
            aria-label="Executive key metrics"
            className="sp-metrics"
          >
            <Link to="/dashboard/products">
              <StatCard
                label="Active Products"
                value={fmtCount(overview?.total_products)}
                subtext="Catalog SKUs in scope"
                icon={<Package size={18} />}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/warehouses">
              <StatCard
                label="Warehouses"
                value={fmtCount(overview?.total_warehouses)}
                subtext="Active locations in scope"
                icon={<WarehouseIcon size={18} />}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/inventory">
              <StatCard
                label="On-Hand Stock"
                value={fmtQty(overview?.total_on_hand_qty)}
                subtext={
                  overview
                    ? `Available: ${fmtQty(overview.total_available_qty)} · Reserved: ${fmtQty(overview.total_reserved_qty)}`
                    : "Available and reserved units"
                }
                icon={<Boxes size={18} />}
                tone="primary"
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/inventory">
              <StatCard
                label="Low Stock Alerts"
                value={fmtCount(overview?.low_stock_count)}
                subtext="At or below threshold"
                icon={<AlertTriangle size={18} />}
                tone={overview && overview.low_stock_count > 0 ? "warning" : "default"}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/inventory">
              <StatCard
                label="Out of Stock"
                value={fmtCount(overview?.out_of_stock_count)}
                subtext="Zero on-hand stock rows"
                icon={<AlertCircle size={18} />}
                tone={overview && overview.out_of_stock_count > 0 ? "danger" : "default"}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/purchase-orders">
              <StatCard
                label="Open Purchase Orders"
                value={fmtCount(overview?.open_purchase_orders)}
                subtext={
                  overview
                    ? `Incoming qty: ${fmtQty(overview.total_incoming_qty)}`
                    : "Submitted, approved & partial"
                }
                icon={<ShoppingCart size={18} />}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/sales-orders">
              <StatCard
                label="Outstanding Sales Orders"
                value={fmtCount(overview?.outstanding_sales_orders)}
                subtext="Submitted, approved & partial"
                icon={<ShoppingBag size={18} />}
                isLoading={isLoading}
              />
            </Link>

            <Link to="/dashboard/stock-transfers">
              <StatCard
                label="In-Transit Transfers"
                value={fmtCount(overview?.transfers_in_transit_count)}
                subtext={
                  overview
                    ? `In-transit qty: ${fmtQty(overview.transfers_in_transit_qty)}`
                    : "Dispatched, awaiting receipt"
                }
                icon={<ArrowLeftRight size={18} />}
                isLoading={isLoading}
              />
            </Link>
          </section>

          {/* Charts Row 1: Stock Movements + Warehouse Distribution */}
          <section
            aria-label="Inventory trends and distribution"
            className="sp-charts"
          >
            {isLoading ? (
              <>
                <div className="sp-card" style={{ padding: "var(--space-4)" }}>
                  <Skeleton height="220px" width="100%" />
                </div>
                <div className="sp-card" style={{ padding: "var(--space-4)" }}>
                  <Skeleton height="220px" width="100%" />
                </div>
              </>
            ) : (
              <>
                <MovementTrendChart
                  title="Stock Movements Over Time"
                  subtitle={`Incoming vs. outgoing quantities (${dateFrom} to ${dateTo})`}
                  data={stockMovements}
                />
                <HorizontalBarChart
                  title="Warehouse On-Hand Stock"
                  subtitle="Current physical stock distribution by location"
                  items={warehouseBarItems}
                  color="var(--color-primary)"
                  emptyText="No warehouse stock balances recorded yet."
                />
              </>
            )}
          </section>

          {/* Charts Row 2: Purchase & Sales Activity */}
          <section
            aria-label="Procurement and sales activity"
            className="sp-charts"
          >
            {isLoading ? (
              <>
                <div className="sp-card" style={{ padding: "var(--space-4)" }}>
                  <Skeleton height="200px" width="100%" />
                </div>
                <div className="sp-card" style={{ padding: "var(--space-4)" }}>
                  <Skeleton height="200px" width="100%" />
                </div>
              </>
            ) : (
              <>
                <ActivityBarChart
                  title="Purchase Order Activity"
                  subtitle={`Order count by period (${dateFrom} to ${dateTo})`}
                  data={purchaseActivity}
                  metric="order_count"
                  metricLabel="Purchase orders"
                  color="var(--color-primary)"
                />
                <ActivityBarChart
                  title="Sales Order Activity"
                  subtitle={`Order count by period (${dateFrom} to ${dateTo})`}
                  data={salesActivity}
                  metric="order_count"
                  metricLabel="Sales orders"
                  color="var(--color-success)"
                />
              </>
            )}
          </section>

          {/* Top Products Row */}
          <section
            aria-label="Top products"
            className="sp-charts"
          >
            {!isLoading && (
              <>
                <HorizontalBarChart
                  title="Top Purchased Products"
                  subtitle={`Accepted received quantity (${dateFrom} to ${dateTo})`}
                  items={topPurchasedItems}
                  color="var(--color-primary)"
                  emptyText="No accepted purchase receipts in this period."
                />
                <HorizontalBarChart
                  title="Top Fulfilled Sales Products"
                  subtitle={`Fulfilled quantity (${dateFrom} to ${dateTo})`}
                  items={topSoldItems}
                  color="var(--color-success)"
                  emptyText="No fulfilled sales orders in this period."
                />
              </>
            )}
          </section>

          {/* Low Stock Watchlist Table */}
          <section
            aria-label="Low stock watchlist"
            className="sp-card-surface sp-table-card"
          >
            <div
              style={{
                padding: "var(--space-4)",
                borderBottom: "1px solid var(--color-border)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "var(--space-3)",
                flexWrap: "wrap",
              }}
            >
              <div>
                <h2 style={{ margin: 0, fontSize: "var(--text-base)", fontWeight: 600 }}>
                  Stock Attention List
                </h2>
                <p style={{ margin: "2px 0 0", fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                  Products currently low or out of stock across permitted warehouses
                </p>
              </div>
              <Link to="/dashboard/inventory" className="sp-btn sp-btn-secondary">
                Open Inventory
              </Link>
            </div>

            {isLoading ? (
              <div style={{ padding: "var(--space-4)", display: "flex", flexDirection: "column", gap: "var(--space-2)" }}>
                <Skeleton height="28px" width="100%" />
                <Skeleton height="28px" width="100%" />
                <Skeleton height="28px" width="100%" />
              </div>
            ) : lowStockProducts.length === 0 ? (
              <div style={{ padding: "var(--space-5)", textAlign: "center", color: "var(--color-text-muted)", fontSize: "var(--text-sm)" }}>
                No low-stock or out-of-stock alerts right now.
              </div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="sp-table" style={{ width: "100%" }}>
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Product</th>
                      <th>Warehouse</th>
                      <th style={{ textAlign: "right" }}>On Hand</th>
                      <th style={{ textAlign: "right" }}>Available</th>
                      <th style={{ textAlign: "right" }}>Incoming</th>
                      <th style={{ textAlign: "right" }}>Threshold</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lowStockProducts.map((item) => (
                      <tr key={`${item.warehouse_id}-${item.product_id}`}>
                        <td style={{ fontFamily: "var(--font-mono, monospace)", fontSize: "var(--text-xs)" }}>
                          {item.sku}
                        </td>
                        <td>{item.product_name}</td>
                        <td>
                          {item.warehouse_name}{" "}
                          <span style={{ color: "var(--color-text-muted)", fontSize: "var(--text-xs)" }}>
                            ({item.warehouse_code})
                          </span>
                        </td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                          {fmtQty(item.on_hand_qty)}
                        </td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                          {fmtQty(item.available_qty)}
                        </td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                          {fmtQty(item.incoming_qty)}
                        </td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                          {fmtQty(item.low_stock_threshold)}
                        </td>
                        <td>
                          <StatusBadge variant={item.stock_status === "OUT_OF_STOCK" ? "danger" : "warning"} dot>
                            {item.stock_status === "OUT_OF_STOCK" ? "Out of Stock" : "Low Stock"}
                          </StatusBadge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <p style={{ margin: 0, fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
            Note: Monetary inventory valuation is intentionally omitted until perpetual product costing is enabled.
          </p>
        </>
      )}
    </div>
  );
}
