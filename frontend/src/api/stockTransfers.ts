import { apiRequest } from "./client";
import type {
  InTransitItem,
  PaginatedTransferResponse,
  StockTransferDetail,
  StockTransferDispatch,
  StockTransferListItem,
  StockTransferReceipt,
  TransferStatus,
} from "../types/stockTransfers";

function q(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export function listTransfers(filters: {
  company_id?: string;
  search?: string;
  status?: TransferStatus | "";
  source_warehouse_id?: string;
  destination_warehouse_id?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedTransferResponse<StockTransferListItem>> {
  return apiRequest(
    `/api/v1/stock-transfers${q({
      company_id: filters.company_id,
      search: filters.search,
      status: filters.status,
      source_warehouse_id: filters.source_warehouse_id,
      destination_warehouse_id: filters.destination_warehouse_id,
      page: filters.page ?? 1,
      page_size: filters.page_size ?? 20,
    })}`
  );
}

export function getTransfer(id: string, companyId?: string): Promise<StockTransferDetail> {
  return apiRequest(`/api/v1/stock-transfers/${id}${q({ company_id: companyId })}`);
}

export function createTransfer(payload: {
  company_id?: string | null;
  source_warehouse_id: string;
  destination_warehouse_id: string;
  transfer_date: string;
  expected_arrival_date?: string | null;
  reason?: string | null;
  notes?: string | null;
  lines: { product_id: string; requested_qty: string; remarks?: string | null }[];
}): Promise<StockTransferDetail> {
  return apiRequest("/api/v1/stock-transfers", {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function updateDraftTransfer(
  id: string,
  payload: {
    source_warehouse_id?: string;
    destination_warehouse_id?: string;
    transfer_date?: string;
    expected_arrival_date?: string | null;
    reason?: string | null;
    notes?: string | null;
    lines?: { product_id: string; requested_qty: string; remarks?: string | null }[];
  }
): Promise<StockTransferDetail> {
  return apiRequest(`/api/v1/stock-transfers/${id}`, {
    method: "PUT",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function submitTransfer(id: string, remarks?: string): Promise<StockTransferDetail> {
  return apiRequest(`/api/v1/stock-transfers/${id}/submit`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ remarks: remarks || null }),
  });
}

export function approveTransfer(
  id: string,
  payload: { remarks?: string | null; lines?: { transfer_line_id: string; approved_qty: string }[] } = {}
): Promise<StockTransferDetail> {
  return apiRequest(`/api/v1/stock-transfers/${id}/approve`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function cancelTransfer(id: string, reason: string): Promise<StockTransferDetail> {
  return apiRequest(`/api/v1/stock-transfers/${id}/cancel`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ reason }),
  });
}

export function dispatchTransfer(
  id: string,
  payload: {
    notes?: string | null;
    override_mismatch?: boolean;
    override_reason?: string | null;
    lines: { transfer_line_id: string; dispatched_qty: string }[];
  },
  idempotencyKey?: string
): Promise<StockTransferDispatch> {
  return apiRequest(`/api/v1/stock-transfers/${id}/dispatch`, {
    method: "POST",
    includeCsrf: true,
    idempotencyKey,
    body: JSON.stringify(payload),
  });
}

export function receiveTransfer(
  id: string,
  payload: {
    notes?: string | null;
    lines: {
      transfer_line_id: string;
      accepted_qty: string;
      rejected_qty: string;
      rejection_reason?: string | null;
      remarks?: string | null;
    }[];
  },
  idempotencyKey?: string
): Promise<StockTransferReceipt> {
  return apiRequest(`/api/v1/stock-transfers/${id}/receipts`, {
    method: "POST",
    includeCsrf: true,
    idempotencyKey,
    body: JSON.stringify(payload),
  });
}

export function listInTransit(companyId?: string): Promise<InTransitItem[]> {
  return apiRequest(`/api/v1/stock-transfers/in-transit${q({ company_id: companyId })}`);
}

export function listTransferReceipts(filters: {
  company_id?: string;
  transfer_id?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedTransferResponse<StockTransferReceipt>> {
  return apiRequest(
    `/api/v1/stock-transfers/receipts${q({
      company_id: filters.company_id,
      transfer_id: filters.transfer_id,
      page: filters.page ?? 1,
      page_size: filters.page_size ?? 20,
    })}`
  );
}
