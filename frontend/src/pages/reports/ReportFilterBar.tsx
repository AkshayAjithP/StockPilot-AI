import { RotateCcw } from "lucide-react";
import { Button, Input, Select } from "../../components/ui";
import type { ReportDatePreset, ReportFilterState } from "../../types/reports";

export interface FilterOption {
  id: string;
  label: string;
}

export function computeDatePreset(preset: ReportDatePreset): { date_from: string; date_to: string } {
  const now = new Date();
  const fmt = (d: Date) => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  };
  const today = fmt(now);
  if (preset === "last_7_days") {
    const start = new Date(now);
    start.setDate(start.getDate() - 6);
    return { date_from: fmt(start), date_to: today };
  }
  if (preset === "last_30_days") {
    const start = new Date(now);
    start.setDate(start.getDate() - 29);
    return { date_from: fmt(start), date_to: today };
  }
  if (preset === "last_90_days") {
    const start = new Date(now);
    start.setDate(start.getDate() - 89);
    return { date_from: fmt(start), date_to: today };
  }
  if (preset === "current_year") {
    return { date_from: `${now.getFullYear()}-01-01`, date_to: today };
  }
  // current_month default
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  return { date_from: fmt(start), date_to: today };
}

export function defaultReportFilters(): ReportFilterState {
  const dates = computeDatePreset("current_month");
  return {
    preset: "current_month",
    date_from: dates.date_from,
    date_to: dates.date_to,
    company_id: "",
    warehouse_id: "",
    category_id: "",
    product_id: "",
    supplier_id: "",
    customer_id: "",
    movement_type: "",
    stock_status: "",
    order_status: "",
    search: "",
    group_by: "day",
  };
}

interface ReportFilterBarProps {
  filters: ReportFilterState;
  onChange: (next: Partial<ReportFilterState>) => void;
  onReset: () => void;
  isSuperAdmin: boolean;
  companies: FilterOption[];
  warehouses: FilterOption[];
  categories: FilterOption[];
  products: FilterOption[];
  suppliers: FilterOption[];
  customers: FilterOption[];
  showDateRange?: boolean;
  showCategory?: boolean;
  showProduct?: boolean;
  showSupplier?: boolean;
  showCustomer?: boolean;
  showMovementType?: boolean;
  showStockStatus?: boolean;
  stockStatusOptions?: { value: string; label: string }[];
  showOrderStatus?: boolean;
  orderStatusOptions?: { value: string; label: string }[];
  showGroupBy?: boolean;
  showSearch?: boolean;
  searchPlaceholder?: string;
}

const MOVEMENT_TYPE_OPTIONS = [
  { value: "", label: "All Movements" },
  { value: "OPENING_STOCK", label: "Opening Stock" },
  { value: "GOODS_RECEIPT", label: "Goods Receipt" },
  { value: "GOODS_ISSUE", label: "Goods Issue" },
  { value: "TRANSFER_IN", label: "Transfer In" },
  { value: "TRANSFER_OUT", label: "Transfer Out" },
  { value: "STOCK_ADJUSTMENT", label: "Stock Adjustment" },
  { value: "REVERSAL", label: "Reversal" },
  { value: "RETURN_IN", label: "Sales Return" },
  { value: "PURCHASE_RETURN", label: "Purchase Return" },
];

export function ReportFilterBar({
  filters,
  onChange,
  onReset,
  isSuperAdmin,
  companies,
  warehouses,
  categories,
  products,
  suppliers,
  customers,
  showDateRange = true,
  showCategory = false,
  showProduct = false,
  showSupplier = false,
  showCustomer = false,
  showMovementType = false,
  showStockStatus = false,
  stockStatusOptions,
  showOrderStatus = false,
  orderStatusOptions,
  showGroupBy = false,
  showSearch = false,
  searchPlaceholder = "Search SKU, name, or document #...",
}: ReportFilterBarProps) {
  const handlePresetChange = (preset: ReportDatePreset) => {
    if (preset === "custom") {
      onChange({ preset });
      return;
    }
    const dates = computeDatePreset(preset);
    onChange({ preset, date_from: dates.date_from, date_to: dates.date_to });
  };

  return (
    <div
      style={{
        background: "var(--color-surface)",
        border: "1px solid var(--color-border)",
        borderRadius: "var(--radius-lg)",
        padding: "var(--space-4)",
        display: "flex",
        flexDirection: "column",
        gap: "var(--space-3)",
      }}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
          gap: "var(--space-3)",
          alignItems: "end",
        }}
      >
        {showDateRange && (
          <>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
              Date Range
              <Select
                aria-label="Date range preset"
                value={filters.preset}
                onChange={(e) => handlePresetChange(e.target.value as ReportDatePreset)}
              >
                <option value="current_month">Current Month</option>
                <option value="last_7_days">Last 7 Days</option>
                <option value="last_30_days">Last 30 Days</option>
                <option value="last_90_days">Last 90 Days</option>
                <option value="current_year">Current Year</option>
                <option value="custom">Custom Range</option>
              </Select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
              From Date
              <Input
                type="date"
                aria-label="From date"
                value={filters.date_from}
                onChange={(e) => onChange({ preset: "custom", date_from: e.target.value })}
              />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
              To Date
              <Input
                type="date"
                aria-label="To date"
                value={filters.date_to}
                onChange={(e) => onChange({ preset: "custom", date_to: e.target.value })}
              />
            </label>
          </>
        )}

        {isSuperAdmin && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Company
            <Select
              aria-label="Filter by company"
              value={filters.company_id}
              onChange={(e) =>
                onChange({
                  company_id: e.target.value,
                  warehouse_id: "",
                  category_id: "",
                  product_id: "",
                  supplier_id: "",
                  customer_id: "",
                })
              }
            >
              <option value="">All Companies</option>
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
          Warehouse
          <Select
            aria-label="Filter by warehouse"
            value={filters.warehouse_id}
            onChange={(e) => onChange({ warehouse_id: e.target.value })}
          >
            <option value="">All Accessible Warehouses</option>
            {warehouses.map((w) => (
              <option key={w.id} value={w.id}>
                {w.label}
              </option>
            ))}
          </Select>
        </label>

        {showCategory && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Category
            <Select
              aria-label="Filter by category"
              value={filters.category_id}
              onChange={(e) => onChange({ category_id: e.target.value })}
            >
              <option value="">All Categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showProduct && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Product
            <Select
              aria-label="Filter by product"
              value={filters.product_id}
              onChange={(e) => onChange({ product_id: e.target.value })}
            >
              <option value="">All Products</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showSupplier && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Supplier
            <Select
              aria-label="Filter by supplier"
              value={filters.supplier_id}
              onChange={(e) => onChange({ supplier_id: e.target.value })}
            >
              <option value="">All Suppliers</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showCustomer && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Customer
            <Select
              aria-label="Filter by customer"
              value={filters.customer_id}
              onChange={(e) => onChange({ customer_id: e.target.value })}
            >
              <option value="">All Customers</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showMovementType && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Movement Type
            <Select
              aria-label="Filter by movement type"
              value={filters.movement_type}
              onChange={(e) => onChange({ movement_type: e.target.value })}
            >
              {MOVEMENT_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showStockStatus && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Stock Status
            <Select
              aria-label="Filter by stock status"
              value={filters.stock_status}
              onChange={(e) => onChange({ stock_status: e.target.value })}
            >
              {(
                stockStatusOptions || [
                  { value: "", label: "All Statuses" },
                  { value: "IN_STOCK", label: "In Stock" },
                  { value: "LOW_STOCK", label: "Low Stock" },
                  { value: "OUT_OF_STOCK", label: "Out of Stock" },
                ]
              ).map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showOrderStatus && orderStatusOptions && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Status
            <Select
              aria-label="Filter by status"
              value={filters.order_status}
              onChange={(e) => onChange({ order_status: e.target.value })}
            >
              {orderStatusOptions.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>
          </label>
        )}

        {showGroupBy && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Group By
            <Select
              aria-label="Group movements by"
              value={filters.group_by}
              onChange={(e) => onChange({ group_by: e.target.value as ReportFilterState["group_by"] })}
            >
              <option value="day">Day</option>
              <option value="week">Week</option>
              <option value="month">Month</option>
              <option value="product">Product</option>
              <option value="warehouse">Warehouse</option>
            </Select>
          </label>
        )}

        {showSearch && (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
            Search
            <Input
              type="search"
              aria-label="Search report"
              placeholder={searchPlaceholder}
              value={filters.search}
              onChange={(e) => onChange({ search: e.target.value })}
            />
          </label>
        )}

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <Button type="button" variant="secondary" onClick={onReset}>
            <RotateCcw size={14} />
            Reset Filters
          </Button>
        </div>
      </div>
    </div>
  );
}
