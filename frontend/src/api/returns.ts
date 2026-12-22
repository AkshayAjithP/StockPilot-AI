import { apiRequest } from "./client";

export interface ReturnLineItem {
  id: string;
  source_line_id: string;
  product_id: string;
  product_sku: string;
  product_name: string;
  quantity: string | null;
  accepted_qty: string | null;
  rejected_qty: string | null;
  unit_price_snapshot: string | null;
  ledger_entry_id: string | null;
}

export interface ReturnItem {
  id: string;
  company_id: string;
  return_type: "PURCHASE_RETURN" | "SALES_RETURN";
  return_number: string;
  status: "DRAFT" | "POSTED" | "CANCELLED";
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  party_name: string;
  order_number: string;
  source_document_id: string;
  source_document_number: string;
  reason: string;
  notes: string | null;
  created_by_name: string;
  posted_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string;
  lines: ReturnLineItem[];
}

export interface PaginatedReturns {
  items: ReturnItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export function listPurchaseReturns(status = "all", page = 1): Promise<PaginatedReturns> {
  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (status !== "all") params.set("status", status);
  return apiRequest<PaginatedReturns>(`/api/v1/returns/purchase?${params.toString()}`);
}

export function postPurchaseReturn(returnId: string): Promise<ReturnItem> {
  return apiRequest<ReturnItem>(`/api/v1/returns/purchase/${encodeURIComponent(returnId)}/post`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function cancelPurchaseReturn(returnId: string, reason: string): Promise<ReturnItem> {
  return apiRequest<ReturnItem>(`/api/v1/returns/purchase/${encodeURIComponent(returnId)}/cancel`, {
    method: "POST",
    body: JSON.stringify({ reason }),
    includeCsrf: true,
  });
}

export function listSalesReturns(status = "all", page = 1): Promise<PaginatedReturns> {
  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (status !== "all") params.set("status", status);
  return apiRequest<PaginatedReturns>(`/api/v1/returns/sales?${params.toString()}`);
}

export function postSalesReturn(returnId: string): Promise<ReturnItem> {
  return apiRequest<ReturnItem>(`/api/v1/returns/sales/${encodeURIComponent(returnId)}/post`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function cancelSalesReturn(returnId: string, reason: string): Promise<ReturnItem> {
  return apiRequest<ReturnItem>(`/api/v1/returns/sales/${encodeURIComponent(returnId)}/cancel`, {
    method: "POST",
    body: JSON.stringify({ reason }),
    includeCsrf: true,
  });
}
