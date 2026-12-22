import { apiRequest } from "./client";

export interface DocumentReversalLineSummary {
  product_id: string;
  reversed_accepted_qty?: string;
  ignored_rejected_qty?: string;
  reversed_issued_qty?: string;
  reservation_restored?: boolean;
  original_ledger_entry_id: string | null;
  compensating_ledger_entry_id: string | null;
}

export interface DocumentReversalItem {
  id: string;
  company_id: string;
  warehouse: { id: string; code: string; name: string };
  document_type: "GOODS_RECEIPT" | "GOODS_ISSUE";
  original_document_id: string;
  original_document_number: string;
  reversal_number: string;
  parent_order_id: string;
  parent_order_number: string;
  reason: string;
  notes: string | null;
  status: string;
  reversed_by: { id: string; email: string; full_name: string; role: string };
  reversed_at: string;
  line_summary_json: DocumentReversalLineSummary[];
  created_at: string;
}

export interface PaginatedDocumentReversals {
  items: DocumentReversalItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export function listDocumentReversals(filters: {
  document_type?: string;
  warehouse_id?: string;
  search?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedDocumentReversals> {
  const params = new URLSearchParams();
  if (filters.document_type && filters.document_type !== "all") params.set("document_type", filters.document_type);
  if (filters.warehouse_id && filters.warehouse_id !== "all") params.set("warehouse_id", filters.warehouse_id);
  if (filters.search) params.set("search", filters.search);
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));
  const query = params.toString();
  return apiRequest<PaginatedDocumentReversals>(`/api/v1/reversals${query ? `?${query}` : ""}`);
}

export function reverseGoodsReceiptRequest(
  receiptId: string,
  payload: { reason: string; notes?: string }
): Promise<DocumentReversalItem> {
  return apiRequest<DocumentReversalItem>(
    `/api/v1/reversals/goods-receipts/${encodeURIComponent(receiptId)}`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      includeCsrf: true,
    }
  );
}

export function reverseGoodsIssueRequest(
  issueId: string,
  payload: { reason: string; notes?: string }
): Promise<DocumentReversalItem> {
  return apiRequest<DocumentReversalItem>(
    `/api/v1/reversals/goods-issues/${encodeURIComponent(issueId)}`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      includeCsrf: true,
    }
  );
}
