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
  AmountsText,
  Button,
  Card,
  CardHeader,
  DateTimeText,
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

function badgeVariantForStatus(status: string): "success" | "warning" | "danger" | "info" | "primary" | "neutral" {
  switch (status) {
    case "IN_STOCK":
    case "FULLY_RECEIVED":
    case "FULLY_FULFILLED":
    case "POSTED":
      return "success";
    case "LOW_STOCK":
    case "PARTIALLY_RECEIVED":
    case "PARTIALLY_FULFILLED":
      return "warning";
    case "OUT_OF_STOCK":
      return "danger";
    case "SUBMITTED":
      return "info";
    case "APPROVED":
    case "DISPATCH":
      return "primary";
    case "CANCELLED":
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
    <div className="sp-inventory-stack">
      <PageHeader
        title="Reports & Analytics"
        subtitle="Operational, inventory, purchasing, sales, transfer, and valuation reports generated from live transactional records."
        actions={
          <div className="sp-doc-buttons">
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
        className="sp-tabs-joined"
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
        <div className="sp-inventory-stack">
          <Card padding="none" className="sp-list-panel">
            <div className="sp-stat-grid is-strip">
              <StatCard label="Active Products" value={overview?.total_products ?? 0} icon={<Package size={16} />} isLoading={loading} />
              <StatCard label="Active Warehouses" value={overview?.total_warehouses ?? 0} icon={<Warehouse size={16} />} isLoading={loading} />
              <StatCard className="is-wide" label="On-Hand Stock" value={fmtQty(overview?.total_on_hand_qty)} subtext={`Available: ${fmtQty(overview?.total_available_qty)}`} icon={<Boxes size={16} />} tone="primary" isLoading={loading} />
              <StatCard label="Low / Out of Stock" value={`${overview?.low_stock_count ?? 0} / ${overview?.out_of_stock_count ?? 0}`} icon={<AlertTriangle size={16} />} tone={(overview?.low_stock_count || 0) + (overview?.out_of_stock_count || 0) > 0 ? "warning" : "success"} isLoading={loading} />
              <StatCard label="Open Purchase Orders" value={overview?.open_purchase_orders ?? 0} icon={<ShoppingCart size={16} />} isLoading={loading} />
              <StatCard label="Outstanding Sales Orders" value={overview?.outstanding_sales_orders ?? 0} icon={<ShoppingBag size={16} />} isLoading={loading} />
              <StatCard label="Transfers in Transit" value={overview?.transfers_in_transit_count ?? 0} subtext={`Qty: ${fmtQty(overview?.transfers_in_transit_qty)}`} icon={<ArrowLeftRight size={16} />} isLoading={loading} />
            </div>
          </Card>

          <Card padding="none" className="sp-report-charts">
            <div className="sp-overview-charts">
              <div className="sp-charts sp-charts-lead">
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
              </div>
              <div className="sp-charts is-thirds">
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
                  color="var(--color-primary)"
                  metricLabel="Fulfilled Qty"
                />
                <ActivityBarChart
                  title="Transfer Activity Over Time"
                  subtitle="Dispatched quantities across inter-warehouse transfers."
                  data={overview?.transfer_activity_over_time ?? []}
                  color="var(--color-primary)"
                  metricLabel="Dispatched Qty"
                />
              </div>
              <div className="sp-charts">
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
                  color="var(--color-primary)"
                />
              </div>
            </div>
          </Card>

          <Card padding="none" className="sp-list-panel">
            <CardHeader title="Low-Stock & Out-of-Stock Products" description="Items at or below their configured warehouse reorder threshold." />
            {loading ? (
              <TableSkeleton rows={4} columns={6} />
            ) : !overview || overview.low_stock_products.length === 0 ? (
              <EmptyState title="No low-stock alerts" description="All tracked warehouse balances are above their reorder thresholds." />
            ) : (
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">SKU</th>
                      <th role="columnheader">Product</th>
                      <th role="columnheader">Warehouse</th>
                      <th role="columnheader" className="sp-num-cell">On Hand</th>
                      <th role="columnheader" className="sp-num-cell">Threshold</th>
                      <th role="columnheader">Status</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {overview.low_stock_products.map((item) => (
                      <tr role="row" key={`${item.warehouse_id}-${item.product_id}`}>
                        <td role="cell" className="sp-rec-code" data-label="SKU"><span className="sp-mono-code">{item.sku}</span></td>
                        <td role="cell" className="sp-rec-lead"><strong>{item.product_name}</strong></td>
                        <td role="cell" className="is-wide" data-label="Warehouse">{item.warehouse_name}</td>
                        <td role="cell" className="sp-num-cell" data-label="On Hand">{fmtQty(item.on_hand_qty)}</td>
                        <td role="cell" className="sp-num-cell" data-label="Threshold">{fmtQty(item.low_stock_threshold)}</td>
                        <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* ---------------- INVENTORY REPORTS ---------------- */}
      {category === "inventory" && (
        <div className="sp-inventory-stack">
          <Tabs<InventorySubTab>
            className="sp-tabs-joined"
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
            <div className="sp-inventory-stack">
              <Card padding="none" className="sp-list-panel">
                <div className="sp-stat-grid is-strip">
                  <StatCard label="Active Products" value={invSummary?.total_active_products ?? 0} isLoading={loading} />
                  <StatCard label="Warehouses" value={invSummary?.total_warehouses ?? 0} isLoading={loading} />
                  <StatCard className="is-wide" label="Total On-Hand" value={fmtQty(invSummary?.total_on_hand_qty)} tone="primary" isLoading={loading} />
                  <StatCard label="Reserved" value={fmtQty(invSummary?.total_reserved_qty)} isLoading={loading} />
                  <StatCard label="Available" value={fmtQty(invSummary?.total_available_qty)} tone="success" isLoading={loading} />
                  <StatCard label="Incoming" value={fmtQty(invSummary?.total_incoming_qty)} isLoading={loading} />
                  <StatCard label="Low / Out of Stock" value={`${invSummary?.low_stock_count ?? 0} / ${invSummary?.out_of_stock_count ?? 0}`} tone="warning" isLoading={loading} />
                </div>
              </Card>

              {invSummary && !invSummary.valuation_available && (
                <Alert variant="info">
                  <strong>Inventory Value Unavailable:</strong> {invSummary.valuation_note}
                </Alert>
              )}

              <Card padding="none" className="sp-list-panel">
                <CardHeader title="Warehouse-Wise Breakdown" description="Distinct product counts and stock totals per warehouse." />
                {loading ? (
                  <TableSkeleton rows={3} columns={7} />
                ) : !invSummary?.warehouse_breakdown.length ? (
                  <EmptyState title="No warehouse stock records" description="Add opening stock or receive goods to see warehouse totals." />
                ) : (
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader" className="sp-num-cell">Products</th>
                          <th role="columnheader" className="sp-num-cell">On Hand</th>
                          <th role="columnheader" className="sp-num-cell">Reserved</th>
                          <th role="columnheader" className="sp-num-cell">Available</th>
                          <th role="columnheader" className="sp-num-cell">Incoming</th>
                          <th role="columnheader" className="sp-num-cell">Low / Out</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {invSummary.warehouse_breakdown.map((w) => (
                          <tr role="row" key={w.warehouse_id}>
                            <td role="cell" className="sp-rec-lead"><strong>{w.warehouse_name}</strong> <span className="sp-nowrap">({w.warehouse_code})</span></td>
                            <td role="cell" className="sp-num-cell" data-label="Products">{w.product_count}</td>
                            <td role="cell" className="sp-num-cell" data-label="On Hand">{fmtQty(w.on_hand_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Reserved">{fmtQty(w.reserved_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Available">{fmtQty(w.available_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Incoming">{fmtQty(w.incoming_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Low / Out">{w.low_stock_count} / {w.out_of_stock_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>

              <Card padding="none" className="sp-list-panel">
                <CardHeader title="Category-Wise Breakdown" description="Distinct products and quantities grouped by category." />
                {loading ? (
                  <TableSkeleton rows={3} columns={6} />
                ) : !invSummary?.category_breakdown.length ? (
                  <EmptyState title="No category stock records" description="No inventory balances match the selected filters." />
                ) : (
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Category</th>
                          <th role="columnheader" className="sp-num-cell">Products</th>
                          <th role="columnheader" className="sp-num-cell">On Hand</th>
                          <th role="columnheader" className="sp-num-cell">Reserved</th>
                          <th role="columnheader" className="sp-num-cell">Available</th>
                          <th role="columnheader" className="sp-num-cell">Incoming</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {invSummary.category_breakdown.map((c) => (
                          <tr role="row" key={c.category_id}>
                            <td role="cell" className="sp-rec-lead"><strong>{c.category_name}</strong> <span className="sp-nowrap">({c.category_code})</span></td>
                            <td role="cell" className="sp-num-cell" data-label="Products">{c.product_count}</td>
                            <td role="cell" className="sp-num-cell" data-label="On Hand">{fmtQty(c.on_hand_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Reserved">{fmtQty(c.reserved_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Available">{fmtQty(c.available_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Incoming">{fmtQty(c.incoming_qty)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            </div>
          )}

          {invTab === "current-stock" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Current Stock Report" description="Real-time warehouse stock balances per SKU." />
              {loading ? (
                <TableSkeleton rows={5} columns={9} />
              ) : !curStock?.items.length ? (
                <EmptyState title="No stock records found" description="Adjust filters or record opening stock." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">SKU</th>
                          <th role="columnheader">Product</th>
                          <th role="columnheader">Category</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader" className="sp-num-cell">On Hand</th>
                          <th role="columnheader" className="sp-num-cell">Reserved</th>
                          <th role="columnheader" className="sp-num-cell">Available</th>
                          <th role="columnheader" className="sp-num-cell">Incoming</th>
                          <th role="columnheader">Status</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {curStock.items.map((item) => (
                          <tr role="row" key={`${item.warehouse_id}-${item.product_id}`}>
                            <td role="cell" className="sp-rec-code" data-label="SKU"><span className="sp-mono-code">{item.sku}</span></td>
                            <td role="cell" className="sp-rec-lead"><strong>{item.product_name}</strong></td>
                            <td role="cell" data-label="Category">{item.category_name}</td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{item.warehouse_name}</td>
                            <td role="cell" className="sp-num-cell" data-label="On Hand">{fmtQty(item.on_hand_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Reserved">{fmtQty(item.reserved_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Available">{fmtQty(item.available_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Incoming">{fmtQty(item.incoming_qty)}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={curStock.page} pageSize={curStock.page_size} totalItems={curStock.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {invTab === "low-stock" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Low Stock & Out-of-Stock Report" description="Items at or below configured warehouse thresholds." />
              {loading ? (
                <TableSkeleton rows={5} columns={8} />
              ) : !lowStock?.items.length ? (
                <EmptyState title="All stock levels are healthy" description="No low-stock or out-of-stock products match your filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">SKU</th>
                          <th role="columnheader">Product</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader" className="sp-num-cell">On Hand</th>
                          <th role="columnheader" className="sp-num-cell">Available</th>
                          <th role="columnheader" className="sp-num-cell">Threshold</th>
                          <th role="columnheader" className="sp-num-cell">Suggested Replenish</th>
                          <th role="columnheader">Status</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {lowStock.items.map((item) => (
                          <tr role="row" key={`${item.warehouse_id}-${item.product_id}`}>
                            <td role="cell" className="sp-rec-code" data-label="SKU"><span className="sp-mono-code">{item.sku}</span></td>
                            <td role="cell" className="sp-rec-lead"><strong>{item.product_name}</strong></td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{item.warehouse_name}</td>
                            <td role="cell" className="sp-num-cell" data-label="On Hand">{fmtQty(item.on_hand_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Available">{fmtQty(item.available_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Threshold">{fmtQty(item.low_stock_threshold)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Suggested Replenish">
                              {item.suggested_replenishment_qty !== null && item.suggested_replenishment_qty !== undefined
                                ? fmtQty(item.suggested_replenishment_qty)
                                : "—"}
                            </td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(item.stock_status)}>{item.stock_status.replaceAll("_", " ")}</StatusBadge></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={lowStock.page} pageSize={lowStock.page_size} totalItems={lowStock.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {invTab === "movements" && (
            <div className="sp-inventory-stack">
              <Card padding="none" className="sp-list-panel">
                <div className="sp-stat-grid is-strip">
                  <StatCard label="Opening Balance" value={fmtQty(movements?.opening_balance)} isLoading={loading} />
                  <StatCard label="Total Incoming" value={fmtQty(movements?.total_incoming_qty)} tone="success" isLoading={loading} />
                  <StatCard label="Total Outgoing" value={fmtQty(movements?.total_outgoing_qty)} isLoading={loading} />
                  <StatCard label="Closing Balance" value={fmtQty(movements?.closing_balance)} tone="primary" isLoading={loading} />
                </div>
              </Card>

              <Card padding="none" className="sp-list-panel">
                <CardHeader title={`Grouped Movements (${movements?.group_by ?? filters.group_by})`} description="Opening balance includes all immutable movements before the selected start date." />
                {loading ? (
                  <TableSkeleton rows={4} columns={6} />
                ) : !movements?.groups.length ? (
                  <EmptyState title="No movements in this period" description="Try expanding the date range or resetting filters." />
                ) : (
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Group</th>
                          <th role="columnheader" className="sp-num-cell">Incoming</th>
                          <th role="columnheader" className="sp-num-cell">Outgoing</th>
                          <th role="columnheader" className="sp-num-cell">Net Change</th>
                          <th role="columnheader" className="sp-num-cell">Entries</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {movements.groups.map((g) => (
                          <tr role="row" key={g.group_key}>
                            <td role="cell" className="sp-rec-lead"><strong>{g.label}</strong></td>
                            <td role="cell" className="sp-num-cell sp-qty-pos" data-label="Incoming">+{fmtQty(g.total_incoming_qty)}</td>
                            <td role="cell" className="sp-num-cell sp-qty-out" data-label="Outgoing">-{fmtQty(g.total_outgoing_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Net Change">{fmtQty(g.net_change)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Entries">{g.entry_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>

              <Card padding="none" className="sp-list-panel">
                <CardHeader title="Movement Details" />
                {loading ? (
                  <TableSkeleton rows={5} columns={8} />
                ) : !movements?.items.length ? (
                  <EmptyState title="No movement entries" description="No ledger entries match the current filters." />
                ) : (
                  <>
                    <div className="sp-table-wrap">
                      <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                        <thead role="rowgroup">
                          <tr role="row">
                            <th role="columnheader">Date</th>
                            <th role="columnheader">Type</th>
                            <th role="columnheader">Reference</th>
                            <th role="columnheader">Product</th>
                            <th role="columnheader">Warehouse</th>
                            <th role="columnheader" className="sp-num-cell">Delta</th>
                            <th role="columnheader" className="sp-num-cell">New Bal</th>
                            <th role="columnheader">By</th>
                          </tr>
                        </thead>
                        <tbody role="rowgroup">
                          {movements.items.map((m) => (
                            <tr role="row" key={m.id}>
                              <td role="cell" className="sp-doc-date" data-label="Date"><DateTimeText text={fmtDateTime(m.transaction_date)} /></td>
                              <td role="cell" className="sp-rec-mark"><StatusBadge variant={Number(m.quantity_delta) >= 0 ? "success" : "neutral"}>{m.movement_type}</StatusBadge></td>
                              <td role="cell" className="sp-rec-code is-wide" data-label="Reference"><span className="sp-mono-code">{m.reference_label}</span></td>
                              <td role="cell" className="sp-rec-lead"><span className="sp-mono-code">{m.sku}</span> — <strong>{m.product_name}</strong></td>
                              <td role="cell" className="is-wide" data-label="Warehouse">{m.warehouse_name}</td>
                              <td role="cell" className="sp-num-cell" data-label="Delta">{fmtQty(m.quantity_delta)}</td>
                              <td role="cell" className="sp-num-cell" data-label="New Bal">{fmtQty(m.new_on_hand)}</td>
                              <td role="cell" data-label="By">{m.performed_by_name}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <Pagination page={movements.page} pageSize={movements.page_size} totalItems={movements.total} onPageChange={setPage} />
                  </>
                )}
              </Card>
            </div>
          )}

          {invTab === "ledger" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Stock Ledger Report" description="Reuses the immutable Stock Ledger query service." />
              {loading ? (
                <TableSkeleton rows={5} columns={9} />
              ) : !ledger?.items.length ? (
                <EmptyState title="No ledger entries found" description="Try adjusting the date range or filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Date</th>
                          <th role="columnheader">Reference</th>
                          <th role="columnheader">Product</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">Movement</th>
                          <th role="columnheader" className="sp-num-cell">Delta</th>
                          <th role="columnheader" className="sp-num-cell">Prev</th>
                          <th role="columnheader" className="sp-num-cell">New</th>
                          <th role="columnheader">Performed By</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {ledger.items.map((row) => (
                          <tr role="row" key={row.id}>
                            <td role="cell" className="sp-doc-date" data-label="Date"><DateTimeText text={fmtDateTime(row.transaction_date)} /></td>
                            <td role="cell" className="sp-rec-code is-wide" data-label="Reference"><span className="sp-mono-code">{row.reference_label || row.reference_type}</span></td>
                            <td role="cell" className="sp-rec-lead"><span className="sp-mono-code">{row.product.sku}</span> — <strong>{row.product.name}</strong></td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{row.warehouse.name}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant="neutral">{row.movement_type}</StatusBadge></td>
                            <td role="cell" className="sp-num-cell" data-label="Delta">{fmtQty(row.quantity_delta)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Prev">{fmtQty(row.previous_balance)}</td>
                            <td role="cell" className="sp-num-cell" data-label="New">{fmtQty(row.new_balance)}</td>
                            <td role="cell" data-label="Performed By">{row.created_by_user?.full_name || row.created_by}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={ledger.page} pageSize={ledger.page_size} totalItems={ledger.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- PURCHASE REPORTS ---------------- */}
      {category === "purchases" && (
        <div className="sp-inventory-stack">
          <Tabs<PurchaseSubTab>
            className="sp-tabs-joined"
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
            <div className="sp-inventory-stack">
              <Card padding="none" className="sp-list-panel">
                <div className="sp-stat-grid is-strip is-money">
                  <StatCard label="Total POs" value={purSummary?.total_purchase_orders ?? 0} subtext={`Draft: ${purSummary?.draft_orders ?? 0} · Cancelled: ${purSummary?.cancelled_orders ?? 0}`} isLoading={loading} />
                  <StatCard label="Open / Partial" value={`${(purSummary?.submitted_orders ?? 0) + (purSummary?.approved_orders ?? 0)} / ${purSummary?.partially_received_orders ?? 0}`} subtext={`Fully Received: ${purSummary?.fully_received_orders ?? 0}`} isLoading={loading} />
                  <StatCard className="is-wide" label="Ordered Value" value={<AmountsText text={fmtCurrencies(purSummary?.ordered_values_by_currency)} />} subtext="Excludes cancelled POs" tone="primary" isLoading={loading} />
                  <StatCard className="is-wide" label="Accepted Receipt Value" value={<AmountsText text={fmtCurrencies(purSummary?.accepted_receipt_values_by_currency)} />} tone="success" isLoading={loading} />
                  <StatCard label="Accepted Qty" value={fmtQty(purSummary?.total_received_accepted_qty)} subtext={`Rejected: ${fmtQty(purSummary?.total_rejected_qty)}`} isLoading={loading} />
                  <StatCard label="Outstanding Qty" value={fmtQty(purSummary?.outstanding_qty)} tone="warning" isLoading={loading} />
                </div>
              </Card>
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
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Purchase Order Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !purOrders?.items.length ? (
                <EmptyState title="No purchase orders found" description="Try expanding your date range or resetting filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">PO #</th>
                          <th role="columnheader">Supplier</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">PO Date</th>
                          <th role="columnheader">Status</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Amount</th>
                          <th role="columnheader" className="sp-num-cell">Received Qty</th>
                          <th role="columnheader" className="sp-num-cell">Outstanding</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {purOrders.items.map((po) => (
                          <tr role="row" key={po.id}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{po.po_number}</strong></td>
                            <td role="cell" className="is-wide" data-label="Supplier">{po.supplier_name}</td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{po.warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="PO Date">{fmtDate(po.po_date)}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(po.status)}>{po.status.replaceAll("_", " ")}</StatusBadge></td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Amount">{po.currency_code} {po.ordered_amount}</td>
                            <td role="cell" className="sp-num-cell" data-label="Received Qty">{fmtQty(po.received_accepted_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Outstanding">{fmtQty(po.outstanding_qty)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={purOrders.page} pageSize={purOrders.page_size} totalItems={purOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "suppliers" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Supplier Purchase Report" description="Grouped by supplier and currency (no cross-currency summing)." />
              {loading ? <TableSkeleton rows={5} columns={7} /> : !supPurchases?.items.length ? (
                <EmptyState title="No supplier purchase activity" description="No non-cancelled purchase orders match the current filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Supplier</th>
                          <th role="columnheader" className="sp-num-cell">PO Count</th>
                          <th role="columnheader">Currency</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Value</th>
                          <th role="columnheader" className="sp-num-cell">Accepted Value</th>
                          <th role="columnheader" className="sp-num-cell">Outstanding Qty</th>
                          <th role="columnheader">Last Purchase</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {supPurchases.items.map((s) => (
                          <tr role="row" key={`${s.supplier_id}-${s.currency_code}`}>
                            <td role="cell" className="sp-rec-lead"><strong>{s.supplier_name}</strong> <span className="sp-nowrap">({s.supplier_code})</span></td>
                            <td role="cell" className="sp-num-cell" data-label="PO Count">{s.purchase_order_count}</td>
                            <td role="cell" data-label="Currency">{s.currency_code}</td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Value">{s.total_ordered_value}</td>
                            <td role="cell" className="sp-num-cell" data-label="Accepted Value">{s.total_accepted_received_value}</td>
                            <td role="cell" className="sp-num-cell" data-label="Outstanding Qty">{fmtQty(s.outstanding_qty)}</td>
                            <td role="cell" className="sp-doc-date" data-label="Last Purchase">{fmtDate(s.last_purchase_date)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={supPurchases.page} pageSize={supPurchases.page_size} totalItems={supPurchases.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "products" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Product Purchase History" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !prodPurchases?.items.length ? (
                <EmptyState title="No product purchase history" description="No PO line items match the selected filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Product</th>
                          <th role="columnheader">Supplier</th>
                          <th role="columnheader">PO #</th>
                          <th role="columnheader">Order Date</th>
                          <th role="columnheader" className="sp-num-cell">Ordered</th>
                          <th role="columnheader" className="sp-num-cell">Accepted</th>
                          <th role="columnheader" className="sp-num-cell">Unit Price</th>
                          <th role="columnheader">Status</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {prodPurchases.items.map((p) => (
                          <tr role="row" key={p.po_line_id}>
                            <td role="cell" className="sp-rec-lead"><span className="sp-mono-code">{p.sku}</span> — <strong>{p.product_name}</strong></td>
                            <td role="cell" className="is-wide" data-label="Supplier">{p.supplier_name}</td>
                            <td role="cell" className="sp-rec-code" data-label="PO #"><span className="sp-mono-code">{p.po_number}</span></td>
                            <td role="cell" className="sp-doc-date" data-label="Order Date">{fmtDate(p.po_date)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered">{fmtQty(p.ordered_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Accepted">{fmtQty(p.accepted_received_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Unit Price">{p.currency_code} {p.unit_purchase_price}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(p.receipt_status)}>{p.receipt_status.replaceAll("_", " ")}</StatusBadge></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={prodPurchases.page} pageSize={prodPurchases.page_size} totalItems={prodPurchases.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {purTab === "receipts" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Goods Receipt Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !receipts?.items.length ? (
                <EmptyState title="No goods receipts found" description="No receipts were posted in the selected date range." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">GRN #</th>
                          <th role="columnheader">PO #</th>
                          <th role="columnheader">Supplier</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">Receipt Date</th>
                          <th role="columnheader" className="sp-num-cell">Accepted</th>
                          <th role="columnheader" className="sp-num-cell">Rejected</th>
                          <th role="columnheader">Received By</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {receipts.items.map((r) => (
                          <tr role="row" key={r.id}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{r.receipt_number}</strong></td>
                            <td role="cell" className="sp-rec-code" data-label="PO #"><span className="sp-mono-code">{r.po_number}</span></td>
                            <td role="cell" className="is-wide" data-label="Supplier">{r.supplier_name}</td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{r.warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="Receipt Date"><DateTimeText text={fmtDateTime(r.receipt_date)} /></td>
                            <td role="cell" className="sp-num-cell sp-qty-pos" data-label="Accepted">{fmtQty(r.accepted_qty)}</td>
                            <td role="cell" className={`sp-num-cell ${Number(r.rejected_qty) > 0 ? "sp-qty-neg" : ""}`.trim()} data-label="Rejected">{fmtQty(r.rejected_qty)}</td>
                            <td role="cell" data-label="Received By">{r.received_by_name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={receipts.page} pageSize={receipts.page_size} totalItems={receipts.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- SALES REPORTS ---------------- */}
      {category === "sales" && (
        <div className="sp-inventory-stack">
          <Tabs<SalesSubTab>
            className="sp-tabs-joined"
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
            <div className="sp-inventory-stack">
              <Card padding="none" className="sp-list-panel">
                <div className="sp-stat-grid is-strip is-money">
                  <StatCard className="is-wide" label="Total SOs" value={salSummary?.total_sales_orders ?? 0} subtext={`Draft: ${salSummary?.draft_orders ?? 0} · Cancelled: ${salSummary?.cancelled_orders ?? 0}`} isLoading={loading} />
                  <StatCard className="is-wide" label="Ordered Value" value={<AmountsText text={fmtCurrencies(salSummary?.ordered_values_by_currency)} />} subtext="Excludes Draft & Cancelled" tone="primary" isLoading={loading} />
                  <StatCard className="is-wide" label="Fulfilled Value" value={<AmountsText text={fmtCurrencies(salSummary?.fulfilled_values_by_currency)} />} subtext="Based on Goods Issues" tone="success" isLoading={loading} />
                  <StatCard label="Fulfilled Qty" value={fmtQty(salSummary?.total_fulfilled_qty)} subtext={`Ordered: ${fmtQty(salSummary?.total_ordered_qty)}`} isLoading={loading} />
                  <StatCard label="Outstanding Qty" value={fmtQty(salSummary?.outstanding_fulfilment_qty)} tone="warning" isLoading={loading} />
                </div>
              </Card>
              <ActivityBarChart
                title="Sales Fulfilment Over Time"
                subtitle="Fulfilled quantities from active sales orders (Draft & Cancelled excluded)."
                data={salSummary?.activity_over_time ?? []}
                color="var(--color-primary)"
                metricLabel="Fulfilled Qty"
              />
            </div>
          )}

          {salTab === "orders" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Sales Order Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !salOrders?.items.length ? (
                <EmptyState title="No sales orders found" description="No sales orders match the current filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">SO #</th>
                          <th role="columnheader">Customer</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">Order Date</th>
                          <th role="columnheader">Status</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Amount</th>
                          <th role="columnheader" className="sp-num-cell">Fulfilled Qty</th>
                          <th role="columnheader" className="sp-num-cell">Outstanding</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {salOrders.items.map((so) => (
                          <tr role="row" key={so.id}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{so.so_number}</strong></td>
                            <td role="cell" className="is-wide" data-label="Customer">{so.customer_name}</td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{so.warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="Order Date">{fmtDate(so.order_date)}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(so.status)}>{so.status.replaceAll("_", " ")}</StatusBadge></td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Amount">{so.currency_code} {so.ordered_amount}</td>
                            <td role="cell" className="sp-num-cell" data-label="Fulfilled Qty">{fmtQty(so.fulfilled_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Outstanding">{fmtQty(so.outstanding_qty)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={salOrders.page} pageSize={salOrders.page_size} totalItems={salOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "customers" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Customer Sales Report" description="Excludes Draft and Cancelled orders; grouped by currency." />
              {loading ? <TableSkeleton rows={5} columns={6} /> : !custSales?.items.length ? (
                <EmptyState title="No customer sales found" description="No active sales orders match your filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Customer</th>
                          <th role="columnheader" className="sp-num-cell">SO Count</th>
                          <th role="columnheader">Currency</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Value</th>
                          <th role="columnheader" className="sp-num-cell">Fulfilled Value</th>
                          <th role="columnheader">Last Order</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {custSales.items.map((c) => (
                          <tr role="row" key={`${c.customer_id}-${c.currency_code}`}>
                            <td role="cell" className="sp-rec-lead"><strong>{c.customer_name}</strong> <span className="sp-nowrap">({c.customer_code})</span></td>
                            <td role="cell" className="sp-num-cell" data-label="SO Count">{c.sales_order_count}</td>
                            <td role="cell" data-label="Currency">{c.currency_code}</td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Value">{c.total_ordered_value}</td>
                            <td role="cell" className="sp-num-cell" data-label="Fulfilled Value">{c.total_fulfilled_value}</td>
                            <td role="cell" className="sp-doc-date" data-label="Last Order">{fmtDate(c.last_order_date)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={custSales.page} pageSize={custSales.page_size} totalItems={custSales.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "products" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Product Sales Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !prodSales?.items.length ? (
                <EmptyState title="No product sales found" description="No active sales order lines match your filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Product</th>
                          <th role="columnheader">Currency</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Qty</th>
                          <th role="columnheader" className="sp-num-cell">Fulfilled Qty</th>
                          <th role="columnheader" className="sp-num-cell">Outstanding</th>
                          <th role="columnheader" className="sp-num-cell">Ordered Value</th>
                          <th role="columnheader" className="sp-num-cell">Fulfilled Value</th>
                          <th role="columnheader" className="sp-num-cell">Avg Price</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {prodSales.items.map((p) => (
                          <tr role="row" key={`${p.product_id}-${p.currency_code}`}>
                            <td role="cell" className="sp-rec-lead"><span className="sp-mono-code">{p.sku}</span> — <strong>{p.product_name}</strong></td>
                            <td role="cell" data-label="Currency">{p.currency_code}</td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Qty">{fmtQty(p.quantity_ordered)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Fulfilled Qty">{fmtQty(p.quantity_fulfilled)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Outstanding">{fmtQty(p.outstanding_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Ordered Value">{p.ordered_sales_value}</td>
                            <td role="cell" className="sp-num-cell" data-label="Fulfilled Value">{p.fulfilled_sales_value}</td>
                            <td role="cell" className="sp-num-cell" data-label="Avg Price">{p.average_selling_price ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={prodSales.page} pageSize={prodSales.page_size} totalItems={prodSales.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {salTab === "goods-issues" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Goods Issue Report" />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !goodsIssues?.items.length ? (
                <EmptyState title="No goods issues found" description="No goods issues were posted in the selected period." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">GI #</th>
                          <th role="columnheader">SO #</th>
                          <th role="columnheader">Customer</th>
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">Issue Date</th>
                          <th role="columnheader">Product</th>
                          <th role="columnheader" className="sp-num-cell">Issued Qty</th>
                          <th role="columnheader">Issued By</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {goodsIssues.items.map((g) => (
                          <tr role="row" key={g.gi_line_id}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{g.issue_number}</strong></td>
                            <td role="cell" className="sp-rec-code" data-label="SO #"><span className="sp-mono-code">{g.so_number}</span></td>
                            <td role="cell" className="is-wide" data-label="Customer">{g.customer_name}</td>
                            <td role="cell" className="is-wide" data-label="Warehouse">{g.warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="Issue Date"><DateTimeText text={fmtDateTime(g.issue_date)} /></td>
                            <td role="cell" className="is-wide" data-label="Product"><span className="sp-mono-code">{g.sku}</span> — {g.product_name}</td>
                            <td role="cell" className="sp-num-cell" data-label="Issued Qty">{fmtQty(g.issued_qty)}</td>
                            <td role="cell" data-label="Issued By">{g.issued_by_name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={goodsIssues.page} pageSize={goodsIssues.page_size} totalItems={goodsIssues.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- TRANSFER REPORTS ---------------- */}
      {category === "transfers" && (
        <div className="sp-inventory-stack">
          <Tabs<TransferSubTab>
            className="sp-tabs-joined"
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
            <div className="sp-inventory-stack">
              <Card padding="none" className="sp-list-panel">
                <div className="sp-stat-grid is-strip">
                  <StatCard className="is-wide" label="Total Transfers" value={trSummary?.total_transfers ?? 0} subtext={`Draft: ${trSummary?.draft_transfers ?? 0} · Cancelled: ${trSummary?.cancelled_transfers ?? 0}`} isLoading={loading} />
                  <StatCard label="Dispatched Qty" value={fmtQty(trSummary?.total_dispatched_qty)} tone="primary" isLoading={loading} />
                  <StatCard label="Accepted Received" value={fmtQty(trSummary?.total_accepted_received_qty)} tone="success" isLoading={loading} />
                  <StatCard label="Rejected Qty" value={fmtQty(trSummary?.total_rejected_qty)} tone={(Number(trSummary?.total_rejected_qty || 0) > 0) ? "danger" : "default"} isLoading={loading} />
                  <StatCard label="In Transit Qty" value={fmtQty(trSummary?.outstanding_in_transit_qty)} subtext="Dispatched − Accepted − Rejected" tone="warning" isLoading={loading} />
                </div>
              </Card>
              <ActivityBarChart
                title="Transfer Dispatch Activity Over Time"
                subtitle="Dispatched quantities across inter-warehouse transfers."
                data={trSummary?.activity_over_time ?? []}
                color="var(--color-primary)"
                metricLabel="Dispatched Qty"
              />
            </div>
          )}

          {trTab === "orders" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Warehouse Transfer Report" />
              {loading ? <TableSkeleton rows={5} columns={9} /> : !trOrders?.items.length ? (
                <EmptyState title="No transfers found" description="No stock transfers match the current filters." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Transfer #</th>
                          <th role="columnheader">Source WH</th>
                          <th role="columnheader">Destination WH</th>
                          <th role="columnheader">Transfer Date</th>
                          <th role="columnheader">Status</th>
                          <th role="columnheader" className="sp-num-cell">Products</th>
                          <th role="columnheader" className="sp-num-cell">Dispatched</th>
                          <th role="columnheader" className="sp-num-cell">Accepted</th>
                          <th role="columnheader" className="sp-num-cell">In Transit</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {trOrders.items.map((t) => (
                          <tr role="row" key={t.id}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{t.transfer_number}</strong></td>
                            <td role="cell" className="is-wide" data-label="Source WH">{t.source_warehouse_name}</td>
                            <td role="cell" className="is-wide" data-label="Destination WH">{t.destination_warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="Transfer Date">{fmtDate(t.transfer_date)}</td>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={badgeVariantForStatus(t.status)}>{t.status.replaceAll("_", " ")}</StatusBadge></td>
                            <td role="cell" className="sp-num-cell" data-label="Products">{t.product_count}</td>
                            <td role="cell" className="sp-num-cell" data-label="Dispatched">{fmtQty(t.dispatched_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Accepted">{fmtQty(t.received_accepted_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="In Transit">{fmtQty(t.outstanding_qty)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={trOrders.page} pageSize={trOrders.page_size} totalItems={trOrders.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {trTab === "in-transit" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Stock in Transit Report" description="In-transit qty = Dispatched − Accepted Received − Rejected." />
              {loading ? <TableSkeleton rows={5} columns={9} /> : !trTransit?.items.length ? (
                <EmptyState title="No stock currently in transit" description="All dispatched transfers have been fully accounted for." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Transfer #</th>
                          <th role="columnheader">Route</th>
                          <th role="columnheader">Product</th>
                          <th role="columnheader" className="sp-num-cell">Dispatched</th>
                          <th role="columnheader" className="sp-num-cell">Accepted</th>
                          <th role="columnheader" className="sp-num-cell">Rejected</th>
                          <th role="columnheader" className="sp-num-cell">Remaining</th>
                          <th role="columnheader">Dispatch Date</th>
                          <th role="columnheader">Expected Arrival</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {trTransit.items.map((it) => (
                          <tr role="row" key={`${it.transfer_id}-${it.product_id}`}>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{it.transfer_number}</strong></td>
                            <td role="cell" className="is-wide" data-label="Route">{it.source_warehouse_name} → {it.destination_warehouse_name}</td>
                            <td role="cell" className="is-wide" data-label="Product"><span className="sp-mono-code">{it.sku}</span> — {it.product_name}</td>
                            <td role="cell" className="sp-num-cell" data-label="Dispatched">{fmtQty(it.dispatched_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Accepted">{fmtQty(it.accepted_received_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Rejected">{fmtQty(it.rejected_qty)}</td>
                            <td role="cell" className="sp-num-cell sp-line-remaining" data-label="Remaining">{fmtQty(it.remaining_in_transit_qty)}</td>
                            <td role="cell" className="sp-doc-date" data-label="Dispatch Date">{fmtDate(it.dispatch_date)}</td>
                            <td role="cell" className="sp-doc-date" data-label="Expected Arrival">{fmtDate(it.expected_arrival_date)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={trTransit.page} pageSize={trTransit.page_size} totalItems={trTransit.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}

          {trTab === "history" && (
            <Card padding="none" className="sp-list-panel">
              <CardHeader title="Transfer History" description="Complete dispatch and receipt audit events with responsible users." />
              {loading ? <TableSkeleton rows={5} columns={8} /> : !trHistory?.items.length ? (
                <EmptyState title="No transfer history events" description="No dispatches or receipts were recorded in this period." />
              ) : (
                <>
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-doc-table sp-master-table sp-report-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Event</th>
                          <th role="columnheader">Document #</th>
                          <th role="columnheader">Transfer #</th>
                          <th role="columnheader">Route</th>
                          <th role="columnheader">Date</th>
                          <th role="columnheader" className="sp-num-cell">Total Qty</th>
                          <th role="columnheader" className="sp-num-cell">Accepted / Rejected</th>
                          <th role="columnheader">Performed By</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {trHistory.items.map((e) => (
                          <tr role="row" key={`${e.event_type}-${e.event_id}`}>
                            <td role="cell" className="sp-rec-mark"><StatusBadge variant={e.event_type === "DISPATCH" ? "primary" : "success"}>{e.event_type}</StatusBadge></td>
                            <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{e.document_number}</strong></td>
                            <td role="cell" className="sp-rec-code" data-label="Transfer #"><span className="sp-mono-code">{e.transfer_number}</span></td>
                            <td role="cell" className="is-wide" data-label="Route">{e.source_warehouse_name} → {e.destination_warehouse_name}</td>
                            <td role="cell" className="sp-doc-date" data-label="Date"><DateTimeText text={fmtDateTime(e.event_date)} /></td>
                            <td role="cell" className="sp-num-cell" data-label="Total Qty">{fmtQty(e.total_qty)}</td>
                            <td role="cell" className="sp-num-cell" data-label="Accepted / Rejected">
                              {e.event_type === "RECEIPT" ? `${fmtQty(e.accepted_qty)} / ${fmtQty(e.rejected_qty)}` : "—"}
                            </td>
                            <td role="cell" data-label="Performed By">{e.actor_name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={trHistory.page} pageSize={trHistory.page_size} totalItems={trHistory.total} onPageChange={setPage} />
                </>
              )}
            </Card>
          )}
        </div>
      )}

      {/* ---------------- STOCK VALUATION ---------------- */}
      {category === "valuation" && (
        <div className="sp-inventory-stack">
          <Alert variant="warning">
            <strong>Stock Valuation Unavailable:</strong>{" "}
            {valuation?.explanation || "Perpetual inventory costing data is not currently configured."}
          </Alert>

          <Card padding="none" className="sp-list-panel">
            <div className="sp-stat-grid is-strip">
              <StatCard label="Valuation Status" value="Unavailable" tone="warning" isLoading={loading} />
              <StatCard label="Costing Method" value={valuation?.costing_method || "Not Configured"} isLoading={loading} />
              <StatCard label="Active Products" value={valuation?.total_active_products ?? 0} isLoading={loading} />
              <StatCard label="Total On-Hand Qty" value={fmtQty(valuation?.total_on_hand_qty)} subtext="Quantity only — no monetary valuation" isLoading={loading} />
            </div>
          </Card>

          <Card padding="none" className="sp-list-panel">
            <CardHeader title="Required Costing Data" description="To enable accurate product-wise and warehouse-wise inventory valuation, the following costing capabilities are required:" />
            <ul className="sp-report-list">
              {(valuation?.required_costing_data ?? []).map((req) => (
                <li key={req}>{req}</li>
              ))}
            </ul>
          </Card>

          <Card padding="none" className="sp-list-panel">
            <CardHeader title="Warehouse Stock Quantity Context" description="Physical stock totals by warehouse (monetary valuation intentionally omitted)." />
            {loading ? <TableSkeleton rows={3} columns={5} /> : !valuation?.warehouse_stock_context.length ? (
              <EmptyState title="No warehouse balances found" />
            ) : (
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">Warehouse</th>
                      <th role="columnheader" className="sp-num-cell">Products</th>
                      <th role="columnheader" className="sp-num-cell">On Hand Qty</th>
                      <th role="columnheader" className="sp-num-cell">Available Qty</th>
                      <th role="columnheader" className="sp-num-cell">Incoming Qty</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {valuation.warehouse_stock_context.map((w) => (
                      <tr role="row" key={w.warehouse_id}>
                        <td role="cell" className="sp-rec-lead"><strong>{w.warehouse_name}</strong> <span className="sp-nowrap">({w.warehouse_code})</span></td>
                        <td role="cell" className="sp-num-cell" data-label="Products">{w.product_count}</td>
                        <td role="cell" className="sp-num-cell" data-label="On Hand Qty">{fmtQty(w.on_hand_qty)}</td>
                        <td role="cell" className="sp-num-cell" data-label="Available Qty">{fmtQty(w.available_qty)}</td>
                        <td role="cell" className="sp-num-cell" data-label="Incoming Qty">{fmtQty(w.incoming_qty)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
      <AdvancedReportsPanel />
    </div>
  );
}
