import { apiRequest } from "./client";
import type {
  GoodsIssue,
  GoodsIssueCreatePayload,
  PaginatedSOResponse,
  ProductSalesHistoryItem,
  ReservationReconciliationResult,
  SOApprovePayload,
  SOStatus,
  SalesHistorySummary,
  SalesOrderCreatePayload,
  SalesOrderDetail,
  SalesOrderListItem,
  SalesOrderUpdatePayload,
} from "../types/salesOrders";

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export function listSalesOrders(filters: {
  company_id?: string;
  search?: string;
  status?: SOStatus | "";
  customer_id?: string;
  warehouse_id?: string;
  product_id?: string;
  order_date_from?: string;
  order_date_to?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedSOResponse<SalesOrderListItem>> {
  const q = buildQuery({
    company_id: filters.company_id,
    search: filters.search,
    status: filters.status,
    customer_id: filters.customer_id,
    warehouse_id: filters.warehouse_id,
    product_id: filters.product_id,
    order_date_from: filters.order_date_from,
    order_date_to: filters.order_date_to,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedSOResponse<SalesOrderListItem>>(`/api/v1/sales-orders${q}`);
}

export function getSalesOrder(soId: string, companyId?: string): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>(`/api/v1/sales-orders/${soId}${buildQuery({ company_id: companyId })}`);
}

export function createSalesOrder(payload: SalesOrderCreatePayload): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>("/api/v1/sales-orders", {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function updateDraftSalesOrder(
  soId: string,
  payload: SalesOrderUpdatePayload
): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>(`/api/v1/sales-orders/${soId}`, {
    method: "PUT",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function submitSalesOrder(soId: string, remarks?: string): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>(`/api/v1/sales-orders/${soId}/submit`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ remarks: remarks || null }),
  });
}

export function approveSalesOrder(
  soId: string,
  payload: SOApprovePayload = {},
  idempotencyKey?: string
): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>(`/api/v1/sales-orders/${soId}/approve`, {
    method: "POST",
    includeCsrf: true,
    idempotencyKey,
    body: JSON.stringify(payload),
  });
}

export function cancelSalesOrder(soId: string, reason: string): Promise<SalesOrderDetail> {
  return apiRequest<SalesOrderDetail>(`/api/v1/sales-orders/${soId}/cancel`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ reason }),
  });
}

export function postGoodsIssue(
  soId: string,
  payload: GoodsIssueCreatePayload,
  idempotencyKey?: string
): Promise<GoodsIssue> {
  return apiRequest<GoodsIssue>(`/api/v1/sales-orders/${soId}/goods-issues`, {
    method: "POST",
    includeCsrf: true,
    idempotencyKey,
    body: JSON.stringify(payload),
  });
}

export function listGoodsIssues(filters: {
  company_id?: string;
  sales_order_id?: string;
  customer_id?: string;
  warehouse_id?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedSOResponse<GoodsIssue>> {
  const q = buildQuery({
    company_id: filters.company_id,
    sales_order_id: filters.sales_order_id,
    customer_id: filters.customer_id,
    warehouse_id: filters.warehouse_id,
    date_from: filters.date_from,
    date_to: filters.date_to,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedSOResponse<GoodsIssue>>(`/api/v1/goods-issues${q}`);
}

export function getSalesHistory(filters: {
  company_id?: string;
  customer_id?: string;
  warehouse_id?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<SalesHistorySummary> {
  const q = buildQuery({
    company_id: filters.company_id,
    customer_id: filters.customer_id,
    warehouse_id: filters.warehouse_id,
    date_from: filters.date_from,
    date_to: filters.date_to,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<SalesHistorySummary>(`/api/v1/sales-orders/history${q}`);
}

export function getProductSalesHistory(
  productId: string,
  filters: { company_id?: string; page?: number; page_size?: number } = {}
): Promise<PaginatedSOResponse<ProductSalesHistoryItem>> {
  const q = buildQuery({
    company_id: filters.company_id,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedSOResponse<ProductSalesHistoryItem>>(
    `/api/v1/sales-orders/products/${productId}/history${q}`
  );
}

export function getReservationReconciliation(
  companyId?: string,
  warehouseId?: string
): Promise<ReservationReconciliationResult> {
  return apiRequest<ReservationReconciliationResult>(
    `/api/v1/sales-orders/reconciliation${buildQuery({ company_id: companyId, warehouse_id: warehouseId })}`
  );
}
