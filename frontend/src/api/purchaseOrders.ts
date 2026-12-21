import { apiRequest } from "./client";
import type {
  GoodsReceipt,
  GoodsReceiptCreatePayload,
  IncomingReconciliationResult,
  POListFilters,
  PaginatedPOResponse,
  ProductPriceHistoryItem,
  PurchaseHistorySummary,
  PurchaseOrderCreatePayload,
  PurchaseOrderDetail,
  PurchaseOrderListItem,
  PurchaseOrderUpdatePayload,
} from "../types/purchaseOrders";

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      sp.set(key, String(val));
    }
  });
  const str = sp.toString();
  return str ? `?${str}` : "";
}

export function listPurchaseOrders(
  filters: POListFilters = {}
): Promise<PaginatedPOResponse<PurchaseOrderListItem>> {
  const q = buildQuery({
    company_id: filters.company_id,
    search: filters.search,
    status: filters.status,
    supplier_id: filters.supplier_id,
    warehouse_id: filters.warehouse_id,
    product_id: filters.product_id,
    po_date_from: filters.po_date_from,
    po_date_to: filters.po_date_to,
    has_outstanding: filters.has_outstanding,
    sort_by: filters.sort_by,
    sort_dir: filters.sort_dir,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedPOResponse<PurchaseOrderListItem>>(`/api/v1/purchase-orders${q}`);
}

export function getPurchaseOrder(poId: string, companyId?: string): Promise<PurchaseOrderDetail> {
  const q = buildQuery({ company_id: companyId });
  return apiRequest<PurchaseOrderDetail>(`/api/v1/purchase-orders/${poId}${q}`);
}

export function createPurchaseOrder(
  payload: PurchaseOrderCreatePayload
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>("/api/v1/purchase-orders", {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function updateDraftPurchaseOrder(
  poId: string,
  payload: PurchaseOrderUpdatePayload
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/v1/purchase-orders/${poId}`, {
    method: "PUT",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function submitPurchaseOrder(
  poId: string,
  remarks?: string
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/v1/purchase-orders/${poId}/submit`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ remarks: remarks || null }),
  });
}

export function approvePurchaseOrder(
  poId: string,
  remarks?: string
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/v1/purchase-orders/${poId}/approve`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ remarks: remarks || null }),
  });
}

export function cancelPurchaseOrder(poId: string, reason: string): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/v1/purchase-orders/${poId}/cancel`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ reason }),
  });
}

export function postGoodsReceipt(
  poId: string,
  payload: GoodsReceiptCreatePayload,
  idempotencyKey?: string
): Promise<GoodsReceipt> {
  return apiRequest<GoodsReceipt>(`/api/v1/purchase-orders/${poId}/receipts`, {
    method: "POST",
    includeCsrf: true,
    idempotencyKey,
    body: JSON.stringify(payload),
  });
}

export function listGoodsReceipts(filters: {
  company_id?: string;
  po_id?: string;
  supplier_id?: string;
  warehouse_id?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedPOResponse<GoodsReceipt>> {
  const q = buildQuery({
    company_id: filters.company_id,
    po_id: filters.po_id,
    supplier_id: filters.supplier_id,
    warehouse_id: filters.warehouse_id,
    date_from: filters.date_from,
    date_to: filters.date_to,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedPOResponse<GoodsReceipt>>(`/api/v1/purchase-orders/receipts${q}`);
}

export function getGoodsReceipt(receiptId: string, companyId?: string): Promise<GoodsReceipt> {
  const q = buildQuery({ company_id: companyId });
  return apiRequest<GoodsReceipt>(`/api/v1/purchase-orders/receipts/${receiptId}${q}`);
}

export function getPurchaseHistory(filters: {
  company_id?: string;
  supplier_id?: string;
  warehouse_id?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PurchaseHistorySummary> {
  const q = buildQuery({
    company_id: filters.company_id,
    supplier_id: filters.supplier_id,
    warehouse_id: filters.warehouse_id,
    status: filters.status,
    date_from: filters.date_from,
    date_to: filters.date_to,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PurchaseHistorySummary>(`/api/v1/purchase-orders/history${q}`);
}

export function getProductPurchaseHistory(
  productId: string,
  filters: { company_id?: string; page?: number; page_size?: number } = {}
): Promise<PaginatedPOResponse<ProductPriceHistoryItem>> {
  const q = buildQuery({
    company_id: filters.company_id,
    page: filters.page ?? 1,
    page_size: filters.page_size ?? 20,
  });
  return apiRequest<PaginatedPOResponse<ProductPriceHistoryItem>>(
    `/api/v1/purchase-orders/products/${productId}/history${q}`
  );
}

export function getIncomingReconciliation(
  companyId?: string,
  warehouseId?: string
): Promise<IncomingReconciliationResult> {
  const q = buildQuery({ company_id: companyId, warehouse_id: warehouseId });
  return apiRequest<IncomingReconciliationResult>(
    `/api/v1/purchase-orders/reconciliation${q}`
  );
}
