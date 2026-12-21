import { API_BASE_URL, apiRequest } from "./client";
import type {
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

export type ReportQueryParams = Record<string, string | number | undefined | null>;

function toQueryString(params?: ReportQueryParams): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && String(val).trim() !== "") {
      sp.set(key, String(val));
    }
  });
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export function buildReportCsvUrl(path: string, params?: ReportQueryParams): string {
  const merged: ReportQueryParams = { ...(params || {}), export: "csv" };
  return `${API_BASE_URL}${path}${toQueryString(merged)}`;
}

export async function downloadReportCsv(path: string, filename: string, params?: ReportQueryParams): Promise<void> {
  const url = buildReportCsvUrl(path, params);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) {
    let message = "Failed to export CSV report.";
    try {
      const data = await res.json();
      if (data?.detail) message = String(data.detail);
    } catch {
      // ignore non-json errors
    }
    throw new Error(message);
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(objectUrl);
}

export const reportsApi = {
  getOverview: (params?: ReportQueryParams) =>
    apiRequest<OverviewReport>(`/api/v1/reports/overview${toQueryString(params)}`),

  getInventorySummary: (params?: ReportQueryParams) =>
    apiRequest<InventorySummaryReport>(`/api/v1/reports/inventory/summary${toQueryString(params)}`),

  getCurrentStock: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<CurrentStockItem>>(`/api/v1/reports/inventory/current-stock${toQueryString(params)}`),

  getLowStock: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<LowStockItem>>(`/api/v1/reports/inventory/low-stock${toQueryString(params)}`),

  getStockMovements: (params?: ReportQueryParams) =>
    apiRequest<StockMovementReport>(`/api/v1/reports/inventory/movements${toQueryString(params)}`),

  getStockLedger: (params?: ReportQueryParams) =>
    apiRequest<StockLedgerReportResponse>(`/api/v1/reports/inventory/ledger${toQueryString(params)}`),

  getPurchaseSummary: (params?: ReportQueryParams) =>
    apiRequest<PurchaseSummaryReport>(`/api/v1/reports/purchases/summary${toQueryString(params)}`),

  getPurchaseOrders: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<PurchaseOrderReportItem>>(`/api/v1/reports/purchases/orders${toQueryString(params)}`),

  getSupplierPurchases: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<SupplierPurchaseReportItem>>(`/api/v1/reports/purchases/suppliers${toQueryString(params)}`),

  getProductPurchases: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<ProductPurchaseHistoryItem>>(`/api/v1/reports/purchases/products${toQueryString(params)}`),

  getGoodsReceipts: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<GoodsReceiptReportItem>>(`/api/v1/reports/purchases/receipts${toQueryString(params)}`),

  getSalesSummary: (params?: ReportQueryParams) =>
    apiRequest<SalesSummaryReport>(`/api/v1/reports/sales/summary${toQueryString(params)}`),

  getSalesOrders: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<SalesOrderReportItem>>(`/api/v1/reports/sales/orders${toQueryString(params)}`),

  getCustomerSales: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<CustomerSalesReportItem>>(`/api/v1/reports/sales/customers${toQueryString(params)}`),

  getProductSales: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<ProductSalesReportItem>>(`/api/v1/reports/sales/products${toQueryString(params)}`),

  getGoodsIssues: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<GoodsIssueReportItem>>(`/api/v1/reports/sales/goods-issues${toQueryString(params)}`),

  getTransferSummary: (params?: ReportQueryParams) =>
    apiRequest<TransferSummaryReport>(`/api/v1/reports/transfers/summary${toQueryString(params)}`),

  getTransferOrders: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<TransferOrderReportItem>>(`/api/v1/reports/transfers/orders${toQueryString(params)}`),

  getTransferInTransit: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<TransferInTransitReportItem>>(`/api/v1/reports/transfers/in-transit${toQueryString(params)}`),

  getTransferHistory: (params?: ReportQueryParams) =>
    apiRequest<PaginatedReport<TransferHistoryReportItem>>(`/api/v1/reports/transfers/history${toQueryString(params)}`),

  getValuation: (params?: ReportQueryParams) =>
    apiRequest<StockValuationReport>(`/api/v1/reports/valuation${toQueryString(params)}`),
};
