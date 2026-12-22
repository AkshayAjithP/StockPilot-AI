import { apiRequest } from "./client";

export interface CycleCountRefUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
}

export interface CycleCountLine {
  id: string;
  product: { id: string; sku: string; name: string; unit_of_measure: string };
  uom: string;
  system_on_hand_snapshot: string | null;
  snapshot_at: string | null;
  counted_qty: string | null;
  variance_qty: string | null;
  counted_by: CycleCountRefUser | null;
  counted_at: string | null;
  notes: string | null;
  adjustment_request_id: string | null;
  adjustment_request_status: string | null;
  adjustment_request_number: string | null;
}

export interface CycleCountSummary {
  id: string;
  company_id: string;
  session_number: string;
  name: string;
  description: string | null;
  warehouse: { id: string; code: string; name: string };
  scope_type: "FULL_WAREHOUSE" | "SELECTED_PRODUCTS";
  blind_count: boolean;
  status: "DRAFT" | "IN_PROGRESS" | "PENDING_REVIEW" | "COMPLETED" | "CANCELLED";
  assigned_counter: CycleCountRefUser | null;
  created_by: CycleCountRefUser;
  total_lines: number;
  counted_lines: number;
  discrepancy_lines: number;
  unresolved_lines: number;
  started_at: string | null;
  submitted_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface CycleCountDetail extends CycleCountSummary {
  lines: CycleCountLine[];
}

export interface PaginatedCycleCounts {
  items: CycleCountSummary[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReconcileResult {
  session_id: string;
  created_requests_count: number;
  skipped_zero_variance_count: number;
  already_linked_count: number;
  session: CycleCountDetail;
}

export function listCycleCounts(filters: {
  warehouse_id?: string;
  status?: string;
  search?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedCycleCounts> {
  const params = new URLSearchParams();
  if (filters.warehouse_id && filters.warehouse_id !== "all") params.set("warehouse_id", filters.warehouse_id);
  if (filters.status && filters.status !== "all") params.set("status", filters.status);
  if (filters.search) params.set("search", filters.search);
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));
  const query = params.toString();
  return apiRequest<PaginatedCycleCounts>(`/api/v1/inventory/cycle-counts${query ? `?${query}` : ""}`);
}

export function getCycleCountDetail(sessionId: string): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}`);
}

export function createCycleCount(payload: {
  warehouse_id: string;
  name: string;
  description?: string;
  scope_type: "FULL_WAREHOUSE" | "SELECTED_PRODUCTS";
  product_ids?: string[];
  blind_count?: boolean;
}): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>("/api/v1/inventory/cycle-counts", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function startCycleCount(sessionId: string): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/start`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function recordCycleCountEntry(
  sessionId: string,
  lineId: string,
  payload: { counted_qty: string; notes?: string }
): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(
    `/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/lines/${encodeURIComponent(lineId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
      includeCsrf: true,
    }
  );
}

export function submitCycleCount(sessionId: string): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/submit`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function reconcileCycleCount(sessionId: string): Promise<ReconcileResult> {
  return apiRequest<ReconcileResult>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/reconcile`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function completeCycleCount(sessionId: string): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/complete`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function cancelCycleCount(sessionId: string, reason: string): Promise<CycleCountDetail> {
  return apiRequest<CycleCountDetail>(`/api/v1/inventory/cycle-counts/${encodeURIComponent(sessionId)}/cancel`, {
    method: "POST",
    body: JSON.stringify({ reason }),
    includeCsrf: true,
  });
}
