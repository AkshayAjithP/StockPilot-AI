import { apiRequest } from "./client";
import type {
  AdjustmentRequestCreatePayload,
  AdjustmentRequestFilters,
  AdjustmentRequestItem,
  PaginatedAdjustmentRequests,
} from "../types/adjustmentRequests";

export function listAdjustmentRequests(
  filters: AdjustmentRequestFilters = {}
): Promise<PaginatedAdjustmentRequests> {
  const params = new URLSearchParams();
  if (filters.company_id && filters.company_id !== "all") params.set("company_id", filters.company_id);
  if (filters.warehouse_id && filters.warehouse_id !== "all") params.set("warehouse_id", filters.warehouse_id);
  if (filters.product_id && filters.product_id !== "all") params.set("product_id", filters.product_id);
  if (filters.status && filters.status !== "all") params.set("status", filters.status);
  if (filters.reason_code && filters.reason_code !== "all") params.set("reason_code", filters.reason_code);
  if (filters.search) params.set("search", filters.search);
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));

  const query = params.toString();
  return apiRequest<PaginatedAdjustmentRequests>(
    `/api/v1/inventory/adjustment-requests${query ? `?${query}` : ""}`
  );
}

export function getAdjustmentRequest(requestId: string): Promise<AdjustmentRequestItem> {
  return apiRequest<AdjustmentRequestItem>(
    `/api/v1/inventory/adjustment-requests/${encodeURIComponent(requestId)}`
  );
}

export function createAdjustmentRequest(
  payload: AdjustmentRequestCreatePayload
): Promise<AdjustmentRequestItem> {
  return apiRequest<AdjustmentRequestItem>("/api/v1/inventory/adjustment-requests", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function approveAdjustmentRequest(
  requestId: string,
  decisionNotes?: string
): Promise<AdjustmentRequestItem> {
  return apiRequest<AdjustmentRequestItem>(
    `/api/v1/inventory/adjustment-requests/${encodeURIComponent(requestId)}/approve`,
    {
      method: "POST",
      body: JSON.stringify({ decision_notes: decisionNotes || null }),
      includeCsrf: true,
    }
  );
}

export function rejectAdjustmentRequest(
  requestId: string,
  reason: string
): Promise<AdjustmentRequestItem> {
  return apiRequest<AdjustmentRequestItem>(
    `/api/v1/inventory/adjustment-requests/${encodeURIComponent(requestId)}/reject`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
      includeCsrf: true,
    }
  );
}

export function cancelAdjustmentRequest(
  requestId: string,
  reason?: string
): Promise<AdjustmentRequestItem> {
  return apiRequest<AdjustmentRequestItem>(
    `/api/v1/inventory/adjustment-requests/${encodeURIComponent(requestId)}/cancel`,
    {
      method: "POST",
      body: JSON.stringify({ reason: reason || null }),
      includeCsrf: true,
    }
  );
}
