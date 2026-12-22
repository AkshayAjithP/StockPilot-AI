import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  Boxes,
  DollarSign,
  Download,
  Package,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  Warehouse,
} from "lucide-react";
import { listCategoriesRequest } from "../api/categories";
import { listCompaniesRequest } from "../api/companies";
import { listCustomersRequest } from "../api/customers";
import { listProductsRequest } from "../api/products";
import { downloadReportCsv, reportsApi, type ReportQueryParams } from "../api/reports";
import { listSuppliersRequest } from "../api/suppliers";
import { listWarehousesRequest } from "../api/warehouses";
import {
  ActivityBarChart,
  HorizontalBarChart,
  MovementTrendChart,
} from "../components/charts/ReportCharts";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  DataTable,
  EmptyState,
  PageHeader,
  Pagination,
  StatCard,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { AdvancedReportsPanel } from "../components/reports/AdvancedReportsPanel";
import type {
  CurrencyTotal,
  CurrentStockItem,
  CustomerSalesReportItem,
  GoodsIssueReportItem,
  GoodsReceiptReportItem,
  InventorySummaryReport,
  LowStockItem,
  OverviewReport,
  PaginatedReport,
  ProductPurchaseHistoryItem,
  ProductSalesReportItem,
  PurchaseOrderReportItem,
  PurchaseSummaryReport,
  ReportFilterState,
  SalesOrderReportItem,
  SalesSummaryReport,
  StockLedgerReportResponse,
  StockMovementReport,
  StockValuationReport,
  SupplierPurchaseReportItem,
  TransferHistoryReportItem,
  TransferInTransitReportItem,
  TransferOrderReportItem,
  TransferSummaryReport,
} from "../types/reports";
import {
  defaultReportFilters,
  ReportFilterBar,
  type FilterOption,
} from "./reports/ReportFilterBar";

type ReportCategory = "overview" | "inventory" | "purchases" | "sales" | "transfers" | "valuation";
type InventorySubTab = "summary" | "current-stock" | "low-stock" | "movements" | "ledger";
type PurchaseSubTab = "summary" | "orders" | "suppliers" | "products" | "receipts";
type SalesSubTab = "summary" | "orders" | "customers" | "products" | "goods-issues";
type TransferSubTab = "summary" | "orders" | "in-transit" | "history";

const PAGE_SIZE = 25;

const PO_STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "DRAFT", label: "Draft" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "APPROVED", label: "Approved" },
  { value: "PARTIALLY_RECEIVED", label: "Partially Received" },
  { value: "FULLY_RECEIVED", label: "Fully Received" },
  { value: "CANCELLED", label: "Cancelled" },
];

const SO_STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "DRAFT", label: "Draft" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "APPROVED", label: "Approved" },
  { value: "PARTIALLY_FULFILLED", label: "Partially Fulfilled" },
  { value: "FULLY_FULFILLED", label: "Fully Fulfilled" },
  { value: "CANCELLED", label: "Cancelled" },
];

const TR_STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "DRAFT", label: "Draft" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "APPROVED", label: "Approved" },
  { value: "PARTIALLY_RECEIVED", label: "Partially Received" },
  { value: "FULLY_RECEIVED", label: "Fully Received" },
  { value: "CANCELLED", label: "Cancelled" },
];

function fmtQty(val: string | number | undefined | null): string {
  if (val === undefined || val === null) return "0";
  const n = Number(val);
  if (Number.isNaN(n)) return String(val);
  return n.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function fmtCurrencies(list: CurrencyTotal[] | undefined): string {
  if (!list || list.length === 0) return "0.00";
  return list
    .map((c) => `${c.currency_code} ${Number(c.amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)
    .join(" · ");
}

function fmtDate(val: string | null | undefined): string {
  if (!val) return "—";
  return val.slice(0, 10);
}

function fmtDateTime(val: string | null | undefined): string {
  if (!val) return "—";
  const d = new Date(val);
  if (Number.isNaN(d.getTime())) return val;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function badgeVariantForStatus(status: string): "success" | "warning" | "danger" | "primary" | "neutral" {
  switch (status) {
    case "IN_STOCK":
    case "FULLY_RECEIVED":
    case "FULLY_FULFILLED":
    case "POSTED":
      return "success";
    case "LOW_STOCK":
    case "PARTIALLY_RECEIVED":
    case "PARTIALLY_FULFILLED":
    case "SUBMITTED":
      return "warning";
    case "OUT_OF_STOCK":
    case "CANCELLED":
      return "danger";
    case "APPROVED":
    case "DISPATCH":
      return "primary";
    default:
      return "neutral";
  }
}

export function ReportsPage() {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "superadmin";
  const canReadSuppliers = user?.role !== "warehouse_staff";

  const [category, setCategory] = useState<ReportCategory>("overview");
  const [invTab, setInvTab] = useState<InventorySubTab>("summary");
  const [purTab, setPurTab] = useState<PurchaseSubTab>("summary");
  const [salTab, setSalTab] = useState<SalesSubTab>("summary");
  const [trTab, setTrTab] = useState<TransferSubTab>("summary");

  const [filters, setFilters] = useState<ReportFilterState>(() => defaultReportFilters());
  const [page, setPage] = useState(1);

  const [companies, setCompanies] = useState<FilterOption[]>([]);
  const [warehouses, setWarehouses] = useState<FilterOption[]>([]);
  const [categories, setCategories] = useState<FilterOption[]>([]);
  const [products, setProducts] = useState<FilterOption[]>([]);
  const [suppliers, setSuppliers] = useState<FilterOption[]>([]);
  const [customers, setCustomers] = useState<FilterOption[]>([]);

  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  // Report payloads
  const [overview, setOverview] = useState<OverviewReport | null>(null);
  const [invSummary, setInvSummary] = useState<InventorySummaryReport | null>(null);
  const [curStock, setCurStock] = useState<PaginatedReport<CurrentStockItem> | null>(null);
  const [lowStock, setLowStock] = useState<PaginatedReport<LowStockItem> | null>(null);
  const [movements, setMovements] = useState<StockMovementReport | null>(null);
  const [ledger, setLedger] = useState<StockLedgerReportResponse | null>(null);

  const [purSummary, setPurSummary] = useState<PurchaseSummaryReport | null>(null);
  const [purOrders, setPurOrders] = useState<PaginatedReport<PurchaseOrderReportItem> | null>(null);
  const [supPurchases, setSupPurchases] = useState<PaginatedReport<SupplierPurchaseReportItem> | null>(null);
  const [prodPurchases, setProdPurchases] = useState<PaginatedReport<ProductPurchaseHistoryItem> | null>(null);
  const [receipts, setReceipts] = useState<PaginatedReport<GoodsReceiptReportItem> | null>(null);

  const [salSummary, setSalSummary] = useState<SalesSummaryReport | null>(null);
  const [salOrders, setSalOrders] = useState<PaginatedReport<SalesOrderReportItem> | null>(null);
  const [custSales, setCustSales] = useState<PaginatedReport<CustomerSalesReportItem> | null>(null);
  const [prodSales, setProdSales] = useState<PaginatedReport<ProductSalesReportItem> | null>(null);
  const [goodsIssues, setGoodsIssues] = useState<PaginatedReport<GoodsIssueReportItem> | null>(null);

  const [trSummary, setTrSummary] = useState<TransferSummaryReport | null>(null);
  const [trOrders, setTrOrders] = useState<PaginatedReport<TransferOrderReportItem> | null>(null);
  const [trTransit, setTrTransit] = useState<PaginatedReport<TransferInTransitReportItem> | null>(null);
  const [trHistory, setTrHistory] = useState<PaginatedReport<TransferHistoryReportItem> | null>(null);

  const [valuation, setValuation] = useState<StockValuationReport | null>(null);

  const updateFilters = (patch: Partial<ReportFilterState>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setPage(1);
  };

  const resetFilters = () => {
    setFilters(defaultReportFilters());
    setPage(1);
  };

  // Load filter dropdown metadata respecting permissions & selected company
  useEffect(() => {
    if (!isSuperAdmin) return;
    let active = true;
    listCompaniesRequest()
      .then((res) => {
        if (active) setCompanies(res.map((c) => ({ id: c.id, label: `${c.code} — ${c.name}` })));
      })
      .catch(() => {
        // non-blocking metadata load
      });
    return () => {
      active = false;
    };
  }, [isSuperAdmin]);

  useEffect(() => {
    let active = true;
    const companyParam = isSuperAdmin && filters.company_id ? filters.company_id : undefined;

    listWarehousesRequest(companyParam)
      .then((res) => {
        if (active) setWarehouses(res.map((w) => ({ id: w.id, label: `${w.code} — ${w.name}` })));
      })
      .catch(() => {
        if (active) setWarehouses([]);
      });

    listCategoriesRequest(companyParam)
      .then((res) => {
        if (active) setCategories(res.map((c) => ({ id: c.id, label: `${c.code} — ${c.name}` })));
      })
      .catch(() => {
        if (active) setCategories([]);
      });

    listProductsRequest({ company_id: companyParam })
      .then((res) => {
        if (active) setProducts(res.map((p) => ({ id: p.id, label: `${p.sku} — ${p.name}` })));
      })
      .catch(() => {
        if (active) setProducts([]);
      });

    if (canReadSuppliers) {
      listSuppliersRequest({ company_id: companyParam })
        .then((res) => {
          if (active) setSuppliers(res.map((s) => ({ id: s.id, label: `${s.code} — ${s.name}` })));
        })
        .catch(() => {
          if (active) setSuppliers([]);
        });
    }

    listCustomersRequest({ company_id: companyParam })
      .then((res) => {
        if (active) setCustomers(res.map((c) => ({ id: c.id, label: `${c.code} — ${c.name}` })));
      })
      .catch(() => {
        if (active) setCustomers([]);
      });

    return () => {
      active = false;
    };
  }, [isSuperAdmin, canReadSuppliers, filters.company_id]);

  const commonParams = useMemo<ReportQueryParams>(
    () => ({
      company_id: isSuperAdmin ? filters.company_id : undefined,
      warehouse_id: filters.warehouse_id,
      date_from: filters.date_from,
      date_to: filters.date_to,
    }),
    [isSuperAdmin, filters.company_id, filters.warehouse_id, filters.date_from, filters.date_to]
  );

  const fetchActiveReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    setExportError(null);
    try {
      if (category === "overview") {
        setOverview(await reportsApi.getOverview({ ...commonParams, category_id: filters.category_id }));
      } else if (category === "valuation") {
        setValuation(
          await reportsApi.getValuation({
            company_id: isSuperAdmin ? filters.company_id : undefined,
            warehouse_id: filters.warehouse_id,
            category_id: filters.category_id,
          })
        );
      } else if (category === "inventory") {
        if (invTab === "summary") {
          setInvSummary(
            await reportsApi.getInventorySummary({
              company_id: isSuperAdmin ? filters.company_id : undefined,
              warehouse_id: filters.warehouse_id,
              category_id: filters.category_id,
              product_id: filters.product_id,
            })
          );
        } else if (invTab === "current-stock") {
          setCurStock(
            await reportsApi.getCurrentStock({
              company_id: isSuperAdmin ? filters.company_id : undefined,
              warehouse_id: filters.warehouse_id,
              category_id: filters.category_id,
              product_id: filters.product_id,
              stock_status: filters.stock_status,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (invTab === "low-stock") {
          setLowStock(
            await reportsApi.getLowStock({
              company_id: isSuperAdmin ? filters.company_id : undefined,
              warehouse_id: filters.warehouse_id,
              category_id: filters.category_id,
              product_id: filters.product_id,
              stock_status:
                filters.stock_status === "LOW_STOCK" || filters.stock_status === "OUT_OF_STOCK"
                  ? filters.stock_status
                  : undefined,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (invTab === "movements") {
          setMovements(
            await reportsApi.getStockMovements({
              ...commonParams,
              category_id: filters.category_id,
              product_id: filters.product_id,
              movement_type: filters.movement_type,
              group_by: filters.group_by,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (invTab === "ledger") {
          setLedger(
            await reportsApi.getStockLedger({
              ...commonParams,
              product_id: filters.product_id,
              movement_type: filters.movement_type,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        }
      } else if (category === "purchases") {
        if (purTab === "summary") {
          setPurSummary(
            await reportsApi.getPurchaseSummary({
              ...commonParams,
              supplier_id: filters.supplier_id,
              status: filters.order_status,
            })
          );
        } else if (purTab === "orders") {
          setPurOrders(
            await reportsApi.getPurchaseOrders({
              ...commonParams,
              supplier_id: filters.supplier_id,
              status: filters.order_status,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (purTab === "suppliers") {
          setSupPurchases(
            await reportsApi.getSupplierPurchases({
              ...commonParams,
              supplier_id: filters.supplier_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (purTab === "products") {
          setProdPurchases(
            await reportsApi.getProductPurchases({
              ...commonParams,
              supplier_id: filters.supplier_id,
              product_id: filters.product_id,
              category_id: filters.category_id,
              status: filters.order_status,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (purTab === "receipts") {
          setReceipts(
            await reportsApi.getGoodsReceipts({
              ...commonParams,
              supplier_id: filters.supplier_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        }
      } else if (category === "sales") {
        if (salTab === "summary") {
          setSalSummary(
            await reportsApi.getSalesSummary({
              ...commonParams,
              customer_id: filters.customer_id,
              status: filters.order_status,
            })
          );
        } else if (salTab === "orders") {
          setSalOrders(
            await reportsApi.getSalesOrders({
              ...commonParams,
              customer_id: filters.customer_id,
              status: filters.order_status,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (salTab === "customers") {
          setCustSales(
            await reportsApi.getCustomerSales({
              ...commonParams,
              customer_id: filters.customer_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (salTab === "products") {
          setProdSales(
            await reportsApi.getProductSales({
              ...commonParams,
              customer_id: filters.customer_id,
              product_id: filters.product_id,
              category_id: filters.category_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (salTab === "goods-issues") {
          setGoodsIssues(
            await reportsApi.getGoodsIssues({
              ...commonParams,
              customer_id: filters.customer_id,
              product_id: filters.product_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        }
      } else if (category === "transfers") {
        if (trTab === "summary") {
          setTrSummary(
            await reportsApi.getTransferSummary({
              ...commonParams,
              status: filters.order_status,
            })
          );
        } else if (trTab === "orders") {
          setTrOrders(
            await reportsApi.getTransferOrders({
              ...commonParams,
              status: filters.order_status,
              search: filters.search,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (trTab === "in-transit") {
          setTrTransit(
            await reportsApi.getTransferInTransit({
              company_id: isSuperAdmin ? filters.company_id : undefined,
              warehouse_id: filters.warehouse_id,
              product_id: filters.product_id,
              page,
              page_size: PAGE_SIZE,
            })
          );
        } else if (trTab === "history") {
          setTrHistory(
            await reportsApi.getTransferHistory({
              ...commonParams,
              page,
              page_size: PAGE_SIZE,
            })
          );
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report data.");
    } finally {
      setLoading(false);
    }
  }, [category, invTab, purTab, salTab, trTab, commonParams, filters, page, isSuperAdmin]);

  useEffect(() => {
    void fetchActiveReport();
  }, [fetchActiveReport]);

  const exportConfig = useMemo<{ path: string; filename: string; params: ReportQueryParams } | null>(() => {
    if (category === "inventory") {
      if (invTab === "current-stock") {
        return {
          path: "/api/v1/reports/inventory/current-stock",
          filename: "stockpilot-current-stock.csv",
          params: {
            company_id: isSuperAdmin ? filters.company_id : undefined,
            warehouse_id: filters.warehouse_id,
            category_id: filters.category_id,
            product_id: filters.product_id,
            stock_status: filters.stock_status,
            search: filters.search,
          },
        };
      }
      if (invTab === "low-stock") {
        return {
          path: "/api/v1/reports/inventory/low-stock",
          filename: "stockpilot-low-stock.csv",
          params: {
            company_id: isSuperAdmin ? filters.company_id : undefined,
            warehouse_id: filters.warehouse_id,
            category_id: filters.category_id,
            product_id: filters.product_id,
            stock_status:
              filters.stock_status === "LOW_STOCK" || filters.stock_status === "OUT_OF_STOCK"
                ? filters.stock_status
                : undefined,
            search: filters.search,
          },
        };
      }
      if (invTab === "movements") {
        return {
          path: "/api/v1/reports/inventory/movements",
          filename: `stockpilot-stock-movements-${filters.date_from}-to-${filters.date_to}.csv`,
          params: {
            ...commonParams,
            category_id: filters.category_id,
            product_id: filters.product_id,
            movement_type: filters.movement_type,
            group_by: filters.group_by,
          },
        };
      }
      if (invTab === "ledger") {
        return {
          path: "/api/v1/reports/inventory/ledger",
          filename: `stockpilot-stock-ledger-${filters.date_from}-to-${filters.date_to}.csv`,
          params: {
            ...commonParams,
            product_id: filters.product_id,
            movement_type: filters.movement_type,
            search: filters.search,
          },
        };
      }
    }
    if (category === "purchases") {
      if (purTab === "orders") return { path: "/api/v1/reports/purchases/orders", filename: "stockpilot-purchase-orders.csv", params: { ...commonParams, supplier_id: filters.supplier_id, status: filters.order_status, search: filters.search } };
      if (purTab === "suppliers") return { path: "/api/v1/reports/purchases/suppliers", filename: "stockpilot-supplier-purchases.csv", params: { ...commonParams, supplier_id: filters.supplier_id } };
      if (purTab === "products") return { path: "/api/v1/reports/purchases/products", filename: "stockpilot-product-purchases.csv", params: { ...commonParams, supplier_id: filters.supplier_id, product_id: filters.product_id, category_id: filters.category_id, status: filters.order_status } };
      if (purTab === "receipts") return { path: "/api/v1/reports/purchases/receipts", filename: "stockpilot-goods-receipts.csv", params: { ...commonParams, supplier_id: filters.supplier_id } };
    }
    if (category === "sales") {
      if (salTab === "orders") return { path: "/api/v1/reports/sales/orders", filename: "stockpilot-sales-orders.csv", params: { ...commonParams, customer_id: filters.customer_id, status: filters.order_status, search: filters.search } };
      if (salTab === "customers") return { path: "/api/v1/reports/sales/customers", filename: "stockpilot-customer-sales.csv", params: { ...commonParams, customer_id: filters.customer_id } };
      if (salTab === "products") return { path: "/api/v1/reports/sales/products", filename: "stockpilot-product-sales.csv", params: { ...commonParams, customer_id: filters.customer_id, product_id: filters.product_id, category_id: filters.category_id } };
      if (salTab === "goods-issues") return { path: "/api/v1/reports/sales/goods-issues", filename: "stockpilot-goods-issues.csv", params: { ...commonParams, customer_id: filters.customer_id, product_id: filters.product_id } };
    }
    if (category === "transfers") {
      if (trTab === "orders") return { path: "/api/v1/reports/transfers/orders", filename: "stockpilot-transfers.csv", params: { ...commonParams, status: filters.order_status, search: filters.search } };
      if (trTab === "in-transit") return { path: "/api/v1/reports/transfers/in-transit", filename: "stockpilot-stock-in-transit.csv", params: { company_id: isSuperAdmin ? filters.company_id : undefined, warehouse_id: filters.warehouse_id, product_id: filters.product_id } };
      if (trTab === "history") return { path: "/api/v1/reports/transfers/history", filename: "stockpilot-transfer-history.csv", params: commonParams };
    }
    return null;
  }, [category, invTab, purTab, salTab, trTab, commonParams, filters, isSuperAdmin]);

  const handleExportCsv = async () => {
    if (!exportConfig) return;
    setExporting(true);
    setExportError(null);
    try {
      await downloadReportCsv(exportConfig.path, exportConfig.filename, exportConfig.params);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "CSV export failed.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-5)" }}>
      <PageHeader
        title="Reports & Analytics"
        subtitle="Operational, inventory, purchasing, sales, transfer, and valuation reports generated from live transactional records."
        actions={
          <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
            <Button type="button" variant="secondary" onClick={() => void fetchActiveReport()} disabled={loading}>
              <RefreshCw size={14} />
              Refresh
            </Button>
            {exportConfig && (
              <Button type="button" variant="primary" onClick={() => void handleExportCsv()} disabled={exporting || loading}>
                <Download size={14} />
                {exporting ? "Exporting..." : "Export CSV"}
              </Button>
            )}
          </div>
        }
      />

      <Tabs<ReportCategory>
        ariaLabel="Report categories"
        activeId={category}
        onChange={(next) => {
          setCategory(next);
          setPage(1);
        }}
        items={[
          { id: "overview", label: "Operational Summary", icon: <BarChart3 size={15} /> },
          { id: "inventory", label: "Inventory Reports", icon: <Boxes size={15} /> },
          { id: "purchases", label: "Purchase Reports", icon: <ShoppingCart size={15} /> },
          { id: "sales", label: "Sales Reports", icon: <ShoppingBag size={15} /> },
          { id: "transfers", label: "Stock Transfer Reports", icon: <ArrowLeftRight size={15} /> },
          { id: "valuation", label: "Stock Valuation", icon: <DollarSign size={15} /> },
        ]}
      />

      <ReportFilterBar
        filters={filters}
        onChange={updateFilters}
        onReset={resetFilters}
        isSuperAdmin={isSuperAdmin}
        companies={companies}
        warehouses={warehouses}
        categories={categories}
        products={products}
        suppliers={suppliers}
        customers={customers}
        showDateRange={
          category === "overview" ||
          (category === "inventory" && (invTab === "movements" || invTab === "ledger")) ||
          category === "purchases" ||
          category === "sales" ||
          (category === "transfers" && trTab !== "in-transit")
        }
        showCategory={
          category === "overview" ||
          category === "valuation" ||
          (category === "inventory" && invTab !== "ledger") ||
          (category === "purchases" && purTab === "products") ||
          (category === "sales" && salTab === "products")
        }
        showProduct={
          category === "inventory" ||
          (category === "purchases" && purTab === "products") ||
          (category === "sales" && (salTab === "products" || salTab === "goods-issues")) ||
          (category === "transfers" && trTab === "in-transit")
        }
        showSupplier={category === "purchases"}
        showCustomer={category === "sales"}
        showMovementType={category === "inventory" && (invTab === "movements" || invTab === "ledger")}
        showStockStatus={category === "inventory" && (invTab === "current-stock" || invTab === "low-stock")}
        stockStatusOptions={
          invTab === "low-stock"
            ? [
                { value: "", label: "Low & Out of Stock" },
                { value: "LOW_STOCK", label: "Low Stock" },
                { value: "OUT_OF_STOCK", label: "Out of Stock" },
              ]
            : undefined
        }
        showOrderStatus={
          (category === "purchases" && (purTab === "summary" || purTab === "orders" || purTab === "products")) ||
          (category === "sales" && (salTab === "summary" || salTab === "orders")) ||
          (category === "transfers" && (trTab === "summary" || trTab === "orders"))
        }
        orderStatusOptions={
          category === "purchases" ? PO_STATUS_OPTIONS : category === "sales" ? SO_STATUS_OPTIONS : TR_STATUS_OPTIONS
        }
        showGroupBy={category === "inventory" && invTab === "movements"}
        showSearch={
          (category === "inventory" && (invTab === "current-stock" || invTab === "low-stock" || invTab === "ledger")) ||
          (category === "purchases" && purTab === "orders") ||
          (category === "sales" && salTab === "orders") ||
          (category === "transfers" && trTab === "orders")
        }
      />

      {error && (
        <Alert variant="danger" onDismiss={() => setError(null)}>
          {error}
        </Alert>
      )}
      {exportError && (
        <Alert variant="danger" onDismiss={() => setExportError(null)}>
          {exportError}
        </Alert>
      )}

      {/* ---------------- OPERATIONAL SUMMARY ---------------- */}
      {category === "overview" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-5)" }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "var(--space-4)" }}>
            <StatCard label="Active Products" value={overview?.total_products ?? 0} icon={<Package size={16} />} isLoading={loading} />
            <StatCard label="Active Warehouses" value={overview?.total_warehouses ?? 0} icon={<Warehouse size={16} />} isLoading={loading} />
            <StatCard label="On-Hand Stock" value={fmtQty(overview?.total_on_hand_qty)} subtext={`Available: ${fmtQty(overview?.total_available_qty)}`} icon={<Boxes size={16} />} tone="primary" isLoading={loading} />
            <StatCard label="Low / Out of Stock" value={`${overview?.low_stock_count ?? 0} / ${overview?.out_of_stock_count ?? 0}`} icon={<AlertTriangle size={16} />} tone={(overview?.low_stock_count || 0) + (overview?.out_of_stock_count || 0) > 0 ? "warning" : "success"} isLoading={loading} />
            <StatCard label="Open Purchase Orders" value={overview?.open_purchase_orders ?? 0} icon={<ShoppingCart size={16} />} isLoading={loading} />
            <StatCard label="Outstanding Sales Orders" value={overview?.outstanding_sales_orders ?? 0} icon={<ShoppingBag size={16} />} isLoading={loading} />
            <StatCard label="Transfers in Transit" value={overview?.transfers_in_transit_count ?? 0} subtext={`Qty: ${fmtQty(overview?.transfers_in_transit_qty)}`} icon={<ArrowLeftRight size={16} />} isLoading={loading} />
          </div>

          <div className="sp-charts">
            <MovementTrendChart
              title="Stock Movement Over Time"
              subtitle="Incoming vs outgoing stock quantities from the immutable stock ledger."
              data={overview?.stock_movements_over_time ?? []}
            />
            <HorizontalBarChart
              title="Warehouse Stock Distribution"
              subtitle="On-hand quantity across accessible warehouses."
              items={(overview?.warehouse_distribution ?? []).map((w) => ({
                label: w.warehouse_name,
                sublabel: w.warehouse_code,
                value: Number(w.on_hand_qty),
                displayValue: fmtQty(w.on_hand_qty),
              }))}
            />
            <ActivityBarChart
              title="Purchase Activity Over Time"
              subtitle="Ordered quantities from non-cancelled purchase orders."
              data={overview?.purchase_activity_over_time ?? []}
              color="var(--color-primary)"
              metricLabel="Ordered Qty"
            />
            <ActivityBarChart
              title="Sales Activity Over Time"
              subtitle="Fulfilled quantities from active sales orders (excludes Draft & Cancelled)."
              data={overview?.sales_activity_over_time ?? []}
              color="var(--color-success)"
              metricLabel="Fulfilled Qty"
            />
            <ActivityBarChart
              title="Transfer Activity Over Time"
              subtitle="Dispatched quantities across inter-warehouse transfers."
              data={overview?.transfer_activity_over_time ?? []}
              color="var(--color-warning)"
              metricLabel="Dispatched Qty"
            />
            <HorizontalBarChart
              title="Top Purchased Products"
              subtitle="Ranked by accepted received quantity in selected period."
              items={(overview?.top_purchased_products ?? []).map((p) => ({
                label: p.product_name,
                sublabel: p.sku,
                value: Number(p.quantity),
                displayValue: `${fmtQty(p.quantity)} ${p.unit_of_measure}`,
              }))}
              color="var(--color-primary)"
            />
            <HorizontalBarChart
              title="Top Fulfilled Sales Products"
              subtitle="Ranked by fulfilled (issued) quantity in selected period."
              items={(overview?.top_fulfilled_sales_products ?? []).map((p) => ({
                label: p.product_name,
                sublabel: p.sku,
                value: Number(p.quantity),
                displayValue: `${fmtQty(p.quantity)} ${p.unit_of_measure}`,
              }))}
              color="var(--color-success)"
            />
          </div>

          <Card padding="none">
            <CardHeader title="Low-Stock & Out-of-Stock Products" description="Items at or below their configured warehouse reorder threshold." />
            {loading ? (
              <TableSkeleton rows={4} columns={6} />
            ) : !overview || overview.low_stock_products.length === 0 ? (
              <EmptyState title="No low-stock alerts" description="All tracked warehouse balances are above their reorder thresholds." />
            ) : (
              <DataTable>
                <thead>
                  <tr>
                    <th>SKU</th>
                    <th>Product</th>
                    <th>Warehouse</th>
                    <th style={{ textAlign: "right" }}>On Hand</th>
                    <th style={{ textAlign: "right" }}>Threshold</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.low_stock_products.map((item) => (
                    <tr key={`${item.warehouse_id}-${item.product_id}`}>
                      <td>{item.sku}</td>
                      <td>{item.product_name}</td>
                      <td>{item.warehouse_name}</td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.on_hand_qty)}</td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.low_stock_threshold)}</td>
                      <td><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
            )}
          </Card>
        </div>
      )}

      {/* ---------------- INVENTORY REPORTS ---------------- */}
      {category === "inventory" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Tabs<InventorySubTab>
            ariaLabel="Inventory report views"
            activeId={invTab}
            onChange={(next) => {
              setInvTab(next);
              setPage(1);
            }}
            items={[
              { id: "summary", label: "Inventory Summary" },
              { id: "current-stock", label: "Current Stock" },
              { id: "low-stock", label: "Low Stock" },
              { id: "movements", label: "Stock Movements" },
              { id: "ledger", label: "Stock Ledger" },
            ]}
          />

          {invTab === "summary" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "var(--space-4)" }}>
                <StatCard label="Active Products" value={invSummary?.total_active_products ?? 0} isLoading={loading} />
                <StatCard label="Warehouses" value={invSummary?.total_warehouses ?? 0} isLoading={loading} />
                <StatCard label="Total On-Hand" value={fmtQty(invSummary?.total_on_hand_qty)} tone="primary" isLoading={loading} />
                <StatCard label="Reserved" value={fmtQty(invSummary?.total_reserved_qty)} isLoading={loading} />
                <StatCard label="Available" value={fmtQty(invSummary?.total_available_qty)} tone="success" isLoading={loading} />
                <StatCard label="Incoming" value={fmtQty(invSummary?.total_incoming_qty)} isLoading={loading} />
                <StatCard label="Low / Out of Stock" value={`${invSummary?.low_stock_count ?? 0} / ${invSummary?.out_of_stock_count ?? 0}`} tone="warning" isLoading={loading} />
              </div>

              {invSummary && !invSummary.valuation_available && (
                <Alert variant="info">
                  <strong>Inventory Value Unavailable:</strong> {invSummary.valuation_note}
                </Alert>
              )}

              <Card padding="none">
                <CardHeader title="Warehouse-Wise Breakdown" description="Distinct product counts and stock totals per warehouse." />
                {loading ? (
                  <TableSkeleton rows={3} columns={7} />
                ) : !invSummary?.warehouse_breakdown.length ? (
                  <EmptyState title="No warehouse stock records" description="Add opening stock or receive goods to see warehouse totals." />
                ) : (
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Warehouse</th>
                        <th style={{ textAlign: "right" }}>Products</th>
                        <th style={{ textAlign: "right" }}>On Hand</th>
                        <th style={{ textAlign: "right" }}>Reserved</th>
                        <th style={{ textAlign: "right" }}>Available</th>
                        <th style={{ textAlign: "right" }}>Incoming</th>
                        <th style={{ textAlign: "right" }}>Low / Out</th>
                      </tr>
                    </thead>
                    <tbody>
                      {invSummary.warehouse_breakdown.map((w) => (
                        <tr key={w.warehouse_id}>
                          <td><strong>{w.warehouse_name}</strong> ({w.warehouse_code})</td>
                          <td style={{ textAlign: "right" }}>{w.product_count}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.on_hand_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.reserved_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.available_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.incoming_qty)}</td>
                          <td style={{ textAlign: "right" }}>{w.low_stock_count} / {w.out_of_stock_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                )}
              </Card>

              <Card padding="none">
                <CardHeader title="Category-Wise Breakdown" description="Distinct products and quantities grouped by category." />
                {loading ? (
                  <TableSkeleton rows={3} columns={6} />
                ) : !invSummary?.category_breakdown.length ? (
                  <EmptyState title="No category stock records" description="No inventory balances match the selected filters." />
                ) : (
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Category</th>
                        <th style={{ textAlign: "right" }}>Products</th>
                        <th style={{ textAlign: "right" }}>On Hand</th>
                        <th style={{ textAlign: "right" }}>Reserved</th>
                        <th style={{ textAlign: "right" }}>Available</th>
                        <th style={{ textAlign: "right" }}>Incoming</th>
                      </tr>
                    </thead>
                    <tbody>
                      {invSummary.category_breakdown.map((c) => (
                        <tr key={c.category_id}>
                          <td><strong>{c.category_name}</strong> ({c.category_code})</td>
                          <td style={{ textAlign: "right" }}>{c.product_count}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(c.on_hand_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(c.reserved_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(c.available_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(c.incoming_qty)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                )}
              </Card>
            </div>
          )}

          {invTab === "current-stock" && (
            <Card padding="none">
              <CardHeader title="Current Stock Report" description="Real-time warehouse stock balances per SKU." />
              {loading ? (
                <TableSkeleton rows={5} columns={9} />
              ) : !curStock?.items.length ? (
                <EmptyState title="No stock records found" description="Adjust filters or record opening stock." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>SKU</th>
                        <th>Product</th>
                        <th>Category</th>
                        <th>Warehouse</th>
                        <th style={{ textAlign: "right" }}>On Hand</th>
                        <th style={{ textAlign: "right" }}>Reserved</th>
                        <th style={{ textAlign: "right" }}>Available</th>
                        <th style={{ textAlign: "right" }}>Incoming</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {curStock.items.map((item) => (
                        <tr key={`${item.warehouse_id}-${item.product_id}`}>
                          <td>{item.sku}</td>
                          <td>{item.product_name}</td>
                          <td>{item.category_name}</td>
                          <td>{item.warehouse_name}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.on_hand_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.reserved_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.available_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.incoming_qty)}</td>
                          <td><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={curStock.page} pageSize={curStock.page_size} totalItems={curStock.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {invTab === "low-stock" && (
            <Card padding="none">
              <CardHeader title="Low Stock & Out-of-Stock Report" description="Items at or below configured warehouse thresholds." />
              {loading ? (
                <TableSkeleton rows={5} columns={8} />
              ) : !lowStock?.items.length ? (
                <EmptyState title="All stock levels are healthy" description="No low-stock or out-of-stock products match your filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>SKU</th>
                        <th>Product</th>
                        <th>Warehouse</th>
                        <th style={{ textAlign: "right" }}>On Hand</th>
                        <th style={{ textAlign: "right" }}>Available</th>
                        <th style={{ textAlign: "right" }}>Threshold</th>
                        <th style={{ textAlign: "right" }}>Suggested Replenish</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lowStock.items.map((item) => (
                        <tr key={`${item.warehouse_id}-${item.product_id}`}>
                          <td>{item.sku}</td>
                          <td>{item.product_name}</td>
                          <td>{item.warehouse_name}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.on_hand_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.available_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(item.low_stock_threshold)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                            {item.suggested_replenishment_qty !== null && item.suggested_replenishment_qty !== undefined
                              ? fmtQty(item.suggested_replenishment_qty)
                              : "—"}
                          </td>
                          <td><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={lowStock.page} pageSize={lowStock.page_size} totalItems={lowStock.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {invTab === "movements" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "var(--space-4)" }}>
                <StatCard label="Opening Balance" value={fmtQty(movements?.opening_balance)} isLoading={loading} />
                <StatCard label="Total Incoming" value={fmtQty(movements?.total_incoming_qty)} tone="success" isLoading={loading} />
                <StatCard label="Total Outgoing" value={fmtQty(movements?.total_outgoing_qty)} tone="danger" isLoading={loading} />
                <StatCard label="Closing Balance" value={fmtQty(movements?.closing_balance)} tone="primary" isLoading={loading} />
              </div>

              <Card padding="none">
                <CardHeader title={`Grouped Movements (${movements?.group_by ?? filters.group_by})`} description="Opening balance includes all immutable movements before the selected start date." />
                {loading ? (
                  <TableSkeleton rows={4} columns={6} />
                ) : !movements?.groups.length ? (
                  <EmptyState title="No movements in this period" description="Try expanding the date range or resetting filters." />
                ) : (
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Group</th>
                        <th style={{ textAlign: "right" }}>Incoming</th>
                        <th style={{ textAlign: "right" }}>Outgoing</th>
                        <th style={{ textAlign: "right" }}>Net Change</th>
                        <th style={{ textAlign: "right" }}>Entries</th>
                      </tr>
                    </thead>
                    <tbody>
                      {movements.groups.map((g) => (
                        <tr key={g.group_key}>
                          <td>{g.label}</td>
                          <td style={{ textAlign: "right", color: "var(--color-success)", fontVariantNumeric: "tabular-nums" }}>+{fmtQty(g.total_incoming_qty)}</td>
                          <td style={{ textAlign: "right", color: "var(--color-danger)", fontVariantNumeric: "tabular-nums" }}>-{fmtQty(g.total_outgoing_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(g.net_change)}</td>
                          <td style={{ textAlign: "right" }}>{g.entry_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                )}
              </Card>

              <Card padding="none">
                <CardHeader title="Movement Details" />
                {loading ? (
                  <TableSkeleton rows={5} columns={8} />
                ) : !movements?.items.length ? (
                  <EmptyState title="No movement entries" description="No ledger entries match the current filters." />
                ) : (
                  <>
                    <DataTable>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Type</th>
                          <th>Reference</th>
                          <th>Product</th>
                          <th>Warehouse</th>
                          <th style={{ textAlign: "right" }}>Delta</th>
                          <th style={{ textAlign: "right" }}>New Bal</th>
                          <th>By</th>
                        </tr>
                      </thead>
                      <tbody>
                        {movements.items.map((m) => (
                          <tr key={m.id}>
                            <td>{fmtDateTime(m.transaction_date)}</td>
                            <td><StatusBadge variant={Number(m.quantity_delta) >= 0 ? "success" : "danger"}>{m.movement_type}</StatusBadge></td>
                            <td>{m.reference_label}</td>
                            <td>{m.sku} — {m.product_name}</td>
                            <td>{m.warehouse_name}</td>
                            <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(m.quantity_delta)}</td>
                            <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(m.new_on_hand)}</td>
                            <td>{m.performed_by_name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </DataTable>
                    <Pagination page={movements.page} pageSize={movements.page_size} totalItems={movements.total} onPageChange={setPage} />
                  </>
                )}
              </Card>
            </div>
          )}

          {invTab === "ledger" && (
            <Card padding="none">
              <CardHeader title="Stock Ledger Report" description="Reuses the immutable Stock Ledger query service." />
              {loading ? (
                <TableSkeleton rows={5} columns={9} />
              ) : !ledger?.items.length ? (
                <EmptyState title="No ledger entries found" description="Try adjusting the date range or filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Reference</th>
                        <th>Product</th>
                        <th>Warehouse</th>
                        <th>Movement</th>
                        <th style={{ textAlign: "right" }}>Delta</th>
                        <th style={{ textAlign: "right" }}>Prev</th>
                        <th style={{ textAlign: "right" }}>New</th>
                        <th>Performed By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {ledger.items.map((row) => (
                        <tr key={row.id}>
                          <td>{fmtDateTime(row.transaction_date)}</td>
                          <td>{row.reference_label || row.reference_type}</td>
                          <td>{row.product.sku} — {row.product.name}</td>
                          <td>{row.warehouse.name}</td>
                          <td><StatusBadge variant="neutral">{row.movement_type}</StatusBadge></td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(row.quantity_delta)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(row.previous_balance)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(row.new_balance)}</td>
                          <td>{row.created_by_user?.full_name || row.created_by}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={ledger.page} pageSize={ledger.page_size} totalItems={ledger.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- PURCHASE REPORTS ---------------- */}
      {category === "purchases" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Tabs<PurchaseSubTab>
            ariaLabel="Purchase report views"
            activeId={purTab}
            onChange={(next) => {
              setPurTab(next);
              setPage(1);
            }}
            items={[
              { id: "summary", label: "Purchase Summary" },
              { id: "orders", label: "Purchase Orders" },
              { id: "suppliers", label: "Supplier Purchases" },
              { id: "products", label: "Product History" },
              { id: "receipts", label: "Goods Receipts" },
            ]}
          />

          {purTab === "summary" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "var(--space-4)" }}>
                <StatCard label="Total POs" value={purSummary?.total_purchase_orders ?? 0} subtext={`Draft: ${purSummary?.draft_orders ?? 0} · Cancelled: ${purSummary?.cancelled_orders ?? 0}`} isLoading={loading} />
                <StatCard label="Open / Partial" value={`${(purSummary?.submitted_orders ?? 0) + (purSummary?.approved_orders ?? 0)} / ${purSummary?.partially_received_orders ?? 0}`} subtext={`Fully Received: ${purSummary?.fully_received_orders ?? 0}`} isLoading={loading} />
                <StatCard label="Ordered Value" value={fmtCurrencies(purSummary?.ordered_values_by_currency)} subtext="Excludes cancelled POs" tone="primary" isLoading={loading} />
                <StatCard label="Accepted Receipt Value" value={fmtCurrencies(purSummary?.accepted_receipt_values_by_currency)} tone="success" isLoading={loading} />
                <StatCard label="Accepted Qty" value={fmtQty(purSummary?.total_received_accepted_qty)} subtext={`Rejected: ${fmtQty(purSummary?.total_rejected_qty)}`} isLoading={loading} />
                <StatCard label="Outstanding Qty" value={fmtQty(purSummary?.outstanding_qty)} tone="warning" isLoading={loading} />
              </div>
              <ActivityBarChart
                title="Purchase Activity Over Time"
                subtitle="Ordered quantities grouped across the selected date range (cancelled excluded)."
                data={purSummary?.activity_over_time ?? []}
                color="var(--color-primary)"
                metricLabel="Ordered Qty"
              />
            </div>
          )}

          {purTab === "orders" && (
            <Card padding="none">
              <CardHeader title="Purchase Order Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !purOrders?.items.length ? (
                <EmptyState title="No purchase orders found" description="Try expanding your date range or resetting filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>PO #</th>
                        <th>Supplier</th>
                        <th>Warehouse</th>
                        <th>PO Date</th>
                        <th>Status</th>
                        <th style={{ textAlign: "right" }}>Ordered Amount</th>
                        <th style={{ textAlign: "right" }}>Received Qty</th>
                        <th style={{ textAlign: "right" }}>Outstanding</th>
                      </tr>
                    </thead>
                    <tbody>
                      {purOrders.items.map((po) => (
                        <tr key={po.id}>
                          <td><strong>{po.po_number}</strong></td>
                          <td>{po.supplier_name}</td>
                          <td>{po.warehouse_name}</td>
                          <td>{fmtDate(po.po_date)}</td>
                          <td><StatusBadge variant={badgeVariantForStatus(po.status)}>{po.status.replaceAll("_", " ")}</StatusBadge></td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{po.currency_code} {po.ordered_amount}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(po.received_accepted_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(po.outstanding_qty)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={purOrders.page} pageSize={purOrders.page_size} totalItems={purOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "suppliers" && (
            <Card padding="none">
              <CardHeader title="Supplier Purchase Report" description="Grouped by supplier and currency (no cross-currency summing)." />
              {loading ? <TableSkeleton rows={5} columns={7} /> : !supPurchases?.items.length ? (
                <EmptyState title="No supplier purchase activity" description="No non-cancelled purchase orders match the current filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Supplier</th>
                        <th style={{ textAlign: "right" }}>PO Count</th>
                        <th>Currency</th>
                        <th style={{ textAlign: "right" }}>Ordered Value</th>
                        <th style={{ textAlign: "right" }}>Accepted Value</th>
                        <th style={{ textAlign: "right" }}>Outstanding Qty</th>
                        <th>Last Purchase</th>
                      </tr>
                    </thead>
                    <tbody>
                      {supPurchases.items.map((s) => (
                        <tr key={`${s.supplier_id}-${s.currency_code}`}>
                          <td><strong>{s.supplier_name}</strong> ({s.supplier_code})</td>
                          <td style={{ textAlign: "right" }}>{s.purchase_order_count}</td>
                          <td>{s.currency_code}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{s.total_ordered_value}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{s.total_accepted_received_value}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(s.outstanding_qty)}</td>
                          <td>{fmtDate(s.last_purchase_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={supPurchases.page} pageSize={supPurchases.page_size} totalItems={supPurchases.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "products" && (
            <Card padding="none">
              <CardHeader title="Product Purchase History" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !prodPurchases?.items.length ? (
                <EmptyState title="No product purchase history" description="No PO line items match the selected filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Product</th>
                        <th>Supplier</th>
                        <th>PO #</th>
                        <th>Order Date</th>
                        <th style={{ textAlign: "right" }}>Ordered</th>
                        <th style={{ textAlign: "right" }}>Accepted</th>
                        <th style={{ textAlign: "right" }}>Unit Price</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {prodPurchases.items.map((p) => (
                        <tr key={p.po_line_id}>
                          <td>{p.sku} — {p.product_name}</td>
                          <td>{p.supplier_name}</td>
                          <td>{p.po_number}</td>
                          <td>{fmtDate(p.po_date)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(p.ordered_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(p.accepted_received_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{p.currency_code} {p.unit_purchase_price}</td>
                          <td><StatusBadge variant={badgeVariantForStatus(p.receipt_status)}>{p.receipt_status.replaceAll("_", " ")}</StatusBadge></td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={prodPurchases.page} pageSize={prodPurchases.page_size} totalItems={prodPurchases.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "receipts" && (
            <Card padding="none">
              <CardHeader title="Goods Receipt Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !receipts?.items.length ? (
                <EmptyState title="No goods receipts found" description="No receipts were posted in the selected date range." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>GRN #</th>
                        <th>PO #</th>
                        <th>Supplier</th>
                        <th>Warehouse</th>
                        <th>Receipt Date</th>
                        <th style={{ textAlign: "right" }}>Accepted</th>
                        <th style={{ textAlign: "right" }}>Rejected</th>
                        <th>Received By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {receipts.items.map((r) => (
                        <tr key={r.id}>
                          <td><strong>{r.receipt_number}</strong></td>
                          <td>{r.po_number}</td>
                          <td>{r.supplier_name}</td>
                          <td>{r.warehouse_name}</td>
                          <td>{fmtDateTime(r.receipt_date)}</td>
                          <td style={{ textAlign: "right", color: "var(--color-success)", fontVariantNumeric: "tabular-nums" }}>{fmtQty(r.accepted_qty)}</td>
                          <td style={{ textAlign: "right", color: Number(r.rejected_qty) > 0 ? "var(--color-danger)" : undefined, fontVariantNumeric: "tabular-nums" }}>{fmtQty(r.rejected_qty)}</td>
                          <td>{r.received_by_name}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={receipts.page} pageSize={receipts.page_size} totalItems={receipts.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- SALES REPORTS ---------------- */}
      {category === "sales" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Tabs<SalesSubTab>
            ariaLabel="Sales report views"
            activeId={salTab}
            onChange={(next) => {
              setSalTab(next);
              setPage(1);
            }}
            items={[
              { id: "summary", label: "Sales Summary" },
              { id: "orders", label: "Sales Orders" },
              { id: "customers", label: "Customer Sales" },
              { id: "products", label: "Product Sales" },
              { id: "goods-issues", label: "Goods Issues" },
            ]}
          />

          {salTab === "summary" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "var(--space-4)" }}>
                <StatCard label="Total SOs" value={salSummary?.total_sales_orders ?? 0} subtext={`Draft: ${salSummary?.draft_orders ?? 0} · Cancelled: ${salSummary?.cancelled_orders ?? 0}`} isLoading={loading} />
                <StatCard label="Ordered Value" value={fmtCurrencies(salSummary?.ordered_values_by_currency)} subtext="Excludes Draft & Cancelled" tone="primary" isLoading={loading} />
                <StatCard label="Fulfilled Value" value={fmtCurrencies(salSummary?.fulfilled_values_by_currency)} subtext="Based on Goods Issues" tone="success" isLoading={loading} />
                <StatCard label="Fulfilled Qty" value={fmtQty(salSummary?.total_fulfilled_qty)} subtext={`Ordered: ${fmtQty(salSummary?.total_ordered_qty)}`} isLoading={loading} />
                <StatCard label="Outstanding Qty" value={fmtQty(salSummary?.outstanding_fulfilment_qty)} tone="warning" isLoading={loading} />
              </div>
              <ActivityBarChart
                title="Sales Fulfilment Over Time"
                subtitle="Fulfilled quantities from active sales orders (Draft & Cancelled excluded)."
                data={salSummary?.activity_over_time ?? []}
                color="var(--color-success)"
                metricLabel="Fulfilled Qty"
              />
            </div>
          )}

          {salTab === "orders" && (
            <Card padding="none">
              <CardHeader title="Sales Order Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !salOrders?.items.length ? (
                <EmptyState title="No sales orders found" description="No sales orders match the current filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>SO #</th>
                        <th>Customer</th>
                        <th>Warehouse</th>
                        <th>Order Date</th>
                        <th>Status</th>
                        <th style={{ textAlign: "right" }}>Ordered Amount</th>
                        <th style={{ textAlign: "right" }}>Fulfilled Qty</th>
                        <th style={{ textAlign: "right" }}>Outstanding</th>
                      </tr>
                    </thead>
                    <tbody>
                      {salOrders.items.map((so) => (
                        <tr key={so.id}>
                          <td><strong>{so.so_number}</strong></td>
                          <td>{so.customer_name}</td>
                          <td>{so.warehouse_name}</td>
                          <td>{fmtDate(so.order_date)}</td>
                          <td><StatusBadge variant={badgeVariantForStatus(so.status)}>{so.status.replaceAll("_", " ")}</StatusBadge></td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{so.currency_code} {so.ordered_amount}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(so.fulfilled_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(so.outstanding_qty)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={salOrders.page} pageSize={salOrders.page_size} totalItems={salOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "customers" && (
            <Card padding="none">
              <CardHeader title="Customer Sales Report" description="Excludes Draft and Cancelled orders; grouped by currency." />
              {loading ? <TableSkeleton rows={5} columns={6} /> : !custSales?.items.length ? (
                <EmptyState title="No customer sales found" description="No active sales orders match your filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Customer</th>
                        <th style={{ textAlign: "right" }}>SO Count</th>
                        <th>Currency</th>
                        <th style={{ textAlign: "right" }}>Ordered Value</th>
                        <th style={{ textAlign: "right" }}>Fulfilled Value</th>
                        <th>Last Order</th>
                      </tr>
                    </thead>
                    <tbody>
                      {custSales.items.map((c) => (
                        <tr key={`${c.customer_id}-${c.currency_code}`}>
                          <td><strong>{c.customer_name}</strong> ({c.customer_code})</td>
                          <td style={{ textAlign: "right" }}>{c.sales_order_count}</td>
                          <td>{c.currency_code}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{c.total_ordered_value}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{c.total_fulfilled_value}</td>
                          <td>{fmtDate(c.last_order_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={custSales.page} pageSize={custSales.page_size} totalItems={custSales.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "products" && (
            <Card padding="none">
              <CardHeader title="Product Sales Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !prodSales?.items.length ? (
                <EmptyState title="No product sales found" description="No active sales order lines match your filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Product</th>
                        <th>Currency</th>
                        <th style={{ textAlign: "right" }}>Ordered Qty</th>
                        <th style={{ textAlign: "right" }}>Fulfilled Qty</th>
                        <th style={{ textAlign: "right" }}>Outstanding</th>
                        <th style={{ textAlign: "right" }}>Ordered Value</th>
                        <th style={{ textAlign: "right" }}>Fulfilled Value</th>
                        <th style={{ textAlign: "right" }}>Avg Price</th>
                      </tr>
                    </thead>
                    <tbody>
                      {prodSales.items.map((p) => (
                        <tr key={`${p.product_id}-${p.currency_code}`}>
                          <td>{p.sku} — {p.product_name}</td>
                          <td>{p.currency_code}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(p.quantity_ordered)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(p.quantity_fulfilled)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(p.outstanding_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{p.ordered_sales_value}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{p.fulfilled_sales_value}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{p.average_selling_price ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={prodSales.page} pageSize={prodSales.page_size} totalItems={prodSales.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "goods-issues" && (
            <Card padding="none">
              <CardHeader title="Goods Issue Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !goodsIssues?.items.length ? (
                <EmptyState title="No goods issues found" description="No goods issues were posted in the selected period." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>GI #</th>
                        <th>SO #</th>
                        <th>Customer</th>
                        <th>Warehouse</th>
                        <th>Issue Date</th>
                        <th>Product</th>
                        <th style={{ textAlign: "right" }}>Issued Qty</th>
                        <th>Issued By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {goodsIssues.items.map((g) => (
                        <tr key={g.gi_line_id}>
                          <td><strong>{g.issue_number}</strong></td>
                          <td>{g.so_number}</td>
                          <td>{g.customer_name}</td>
                          <td>{g.warehouse_name}</td>
                          <td>{fmtDateTime(g.issue_date)}</td>
                          <td>{g.sku} — {g.product_name}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(g.issued_qty)}</td>
                          <td>{g.issued_by_name}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={goodsIssues.page} pageSize={goodsIssues.page_size} totalItems={goodsIssues.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- TRANSFER REPORTS ---------------- */}
      {category === "transfers" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Tabs<TransferSubTab>
            ariaLabel="Stock transfer report views"
            activeId={trTab}
            onChange={(next) => {
              setTrTab(next);
              setPage(1);
            }}
            items={[
              { id: "summary", label: "Transfer Summary" },
              { id: "orders", label: "Warehouse Transfers" },
              { id: "in-transit", label: "Stock in Transit" },
              { id: "history", label: "Transfer History" },
            ]}
          />

          {trTab === "summary" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "var(--space-4)" }}>
                <StatCard label="Total Transfers" value={trSummary?.total_transfers ?? 0} subtext={`Draft: ${trSummary?.draft_transfers ?? 0} · Cancelled: ${trSummary?.cancelled_transfers ?? 0}`} isLoading={loading} />
                <StatCard label="Dispatched Qty" value={fmtQty(trSummary?.total_dispatched_qty)} tone="primary" isLoading={loading} />
                <StatCard label="Accepted Received" value={fmtQty(trSummary?.total_accepted_received_qty)} tone="success" isLoading={loading} />
                <StatCard label="Rejected Qty" value={fmtQty(trSummary?.total_rejected_qty)} tone={(Number(trSummary?.total_rejected_qty || 0) > 0) ? "danger" : "default"} isLoading={loading} />
                <StatCard label="In Transit Qty" value={fmtQty(trSummary?.outstanding_in_transit_qty)} subtext="Dispatched − Accepted − Rejected" tone="warning" isLoading={loading} />
              </div>
              <ActivityBarChart
                title="Transfer Dispatch Activity Over Time"
                subtitle="Dispatched quantities across inter-warehouse transfers."
                data={trSummary?.activity_over_time ?? []}
                color="var(--color-warning)"
                metricLabel="Dispatched Qty"
              />
            </div>
          )}

          {trTab === "orders" && (
            <Card padding="none">
              <CardHeader title="Warehouse Transfer Report" />
              {loading ? <TableSkeleton rows={5} columns={9} /> : !trOrders?.items.length ? (
                <EmptyState title="No transfers found" description="No stock transfers match the current filters." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Transfer #</th>
                        <th>Source WH</th>
                        <th>Destination WH</th>
                        <th>Transfer Date</th>
                        <th>Status</th>
                        <th style={{ textAlign: "right" }}>Products</th>
                        <th style={{ textAlign: "right" }}>Dispatched</th>
                        <th style={{ textAlign: "right" }}>Accepted</th>
                        <th style={{ textAlign: "right" }}>In Transit</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trOrders.items.map((t) => (
                        <tr key={t.id}>
                          <td><strong>{t.transfer_number}</strong></td>
                          <td>{t.source_warehouse_name}</td>
                          <td>{t.destination_warehouse_name}</td>
                          <td>{fmtDate(t.transfer_date)}</td>
                          <td><StatusBadge variant={badgeVariantForStatus(t.status)}>{t.status.replaceAll("_", " ")}</StatusBadge></td>
                          <td style={{ textAlign: "right" }}>{t.product_count}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(t.dispatched_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(t.received_accepted_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(t.outstanding_qty)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={trOrders.page} pageSize={trOrders.page_size} totalItems={trOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {trTab === "in-transit" && (
            <Card padding="none">
              <CardHeader title="Stock in Transit Report" description="In-transit qty = Dispatched − Accepted Received − Rejected." />
              {loading ? <TableSkeleton rows={5} columns={9} /> : !trTransit?.items.length ? (
                <EmptyState title="No stock currently in transit" description="All dispatched transfers have been fully accounted for." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Transfer #</th>
                        <th>Route</th>
                        <th>Product</th>
                        <th style={{ textAlign: "right" }}>Dispatched</th>
                        <th style={{ textAlign: "right" }}>Accepted</th>
                        <th style={{ textAlign: "right" }}>Rejected</th>
                        <th style={{ textAlign: "right" }}>Remaining</th>
                        <th>Dispatch Date</th>
                        <th>Expected Arrival</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trTransit.items.map((it) => (
                        <tr key={`${it.transfer_id}-${it.product_id}`}>
                          <td><strong>{it.transfer_number}</strong></td>
                          <td>{it.source_warehouse_name} → {it.destination_warehouse_name}</td>
                          <td>{it.sku} — {it.product_name}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(it.dispatched_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(it.accepted_received_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(it.rejected_qty)}</td>
                          <td style={{ textAlign: "right", fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{fmtQty(it.remaining_in_transit_qty)}</td>
                          <td>{fmtDate(it.dispatch_date)}</td>
                          <td>{fmtDate(it.expected_arrival_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={trTransit.page} pageSize={trTransit.page_size} totalItems={trTransit.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {trTab === "history" && (
            <Card padding="none">
              <CardHeader title="Transfer History" description="Complete dispatch and receipt audit events with responsible users." />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !trHistory?.items.length ? (
                <EmptyState title="No transfer history events" description="No dispatches or receipts were recorded in this period." />
              ) : (
                <>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Event</th>
                        <th>Document #</th>
                        <th>Transfer #</th>
                        <th>Route</th>
                        <th>Date</th>
                        <th style={{ textAlign: "right" }}>Total Qty</th>
                        <th style={{ textAlign: "right" }}>Accepted / Rejected</th>
                        <th>Performed By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trHistory.items.map((e) => (
                        <tr key={`${e.event_type}-${e.event_id}`}>
                          <td><StatusBadge variant={e.event_type === "DISPATCH" ? "primary" : "success"}>{e.event_type}</StatusBadge></td>
                          <td><strong>{e.document_number}</strong></td>
                          <td>{e.transfer_number}</td>
                          <td>{e.source_warehouse_name} → {e.destination_warehouse_name}</td>
                          <td>{fmtDateTime(e.event_date)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(e.total_qty)}</td>
                          <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                            {e.event_type === "RECEIPT" ? `${fmtQty(e.accepted_qty)} / ${fmtQty(e.rejected_qty)}` : "—"}
                          </td>
                          <td>{e.actor_name}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                  <Pagination page={trHistory.page} pageSize={trHistory.page_size} totalItems={trHistory.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- STOCK VALUATION ---------------- */}
      {category === "valuation" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Alert variant="warning">
            <strong>Stock Valuation Unavailable:</strong>{" "}
            {valuation?.explanation || "Perpetual inventory costing data is not currently configured."}
          </Alert>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "var(--space-4)" }}>
            <StatCard label="Valuation Status" value="Unavailable" tone="warning" isLoading={loading} />
            <StatCard label="Costing Method" value={valuation?.costing_method || "Not Configured"} isLoading={loading} />
            <StatCard label="Active Products" value={valuation?.total_active_products ?? 0} isLoading={loading} />
            <StatCard label="Total On-Hand Qty" value={fmtQty(valuation?.total_on_hand_qty)} subtext="Quantity only — no monetary valuation" isLoading={loading} />
          </div>

          <Card>
            <CardHeader title="Required Costing Data" description="To enable accurate product-wise and warehouse-wise inventory valuation, the following costing capabilities are required:" />
            <ul style={{ margin: 0, paddingLeft: "var(--space-5)", display: "flex", flexDirection: "column", gap: "var(--space-2)", fontSize: "var(--text-sm)", color: "var(--color-text-secondary)" }}>
              {(valuation?.required_costing_data ?? []).map((req) => (
                <li key={req}>{req}</li>
              ))}
            </ul>
          </Card>

          <Card padding="none">
            <CardHeader title="Warehouse Stock Quantity Context" description="Physical stock totals by warehouse (monetary valuation intentionally omitted)." />
            {loading ? <TableSkeleton rows={3} columns={5} /> : !valuation?.warehouse_stock_context.length ? (
              <EmptyState title="No warehouse balances found" />
            ) : (
              <DataTable>
                <thead>
                  <tr>
                    <th>Warehouse</th>
                    <th style={{ textAlign: "right" }}>Products</th>
                    <th style={{ textAlign: "right" }}>On Hand Qty</th>
                    <th style={{ textAlign: "right" }}>Available Qty</th>
                    <th style={{ textAlign: "right" }}>Incoming Qty</th>
                  </tr>
                </thead>
                <tbody>
                  {valuation.warehouse_stock_context.map((w) => (
                    <tr key={w.warehouse_id}>
                      <td><strong>{w.warehouse_name}</strong> ({w.warehouse_code})</td>
                      <td style={{ textAlign: "right" }}>{w.product_count}</td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.on_hand_qty)}</td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.available_qty)}</td>
                      <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{fmtQty(w.incoming_qty)}</td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
            )}
          </Card>
        </div>
      )}
      <div className="mt-6">
        <AdvancedReportsPanel />
      </div>
    </div>
  );
}
