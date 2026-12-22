export type AdjustmentRequestType = "INCREASE" | "DECREASE";

export type AdjustmentRequestReasonCode =
  | "CYCLE_COUNT"
  | "DAMAGED"
  | "EXPIRED"
  | "FOUND"
  | "THEFT_LOSS"
  | "DATA_CORRECTION";

export type AdjustmentRequestStatus =
  | "PENDING_APPROVAL"
  | "APPROVED"
  | "REJECTED"
  | "CANCELLED";

export interface AdjustmentRequestRefUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
}

export interface AdjustmentRequestRefWarehouse {
  id: string;
  code: string;
  name: string;
}

export interface AdjustmentRequestRefProduct {
  id: string;
  sku: string;
  name: string;
  unit_of_measure: string;
}

export interface AdjustmentRequestItem {
  id: string;
  company_id: string;
  request_number: string;
  warehouse: AdjustmentRequestRefWarehouse;
  product: AdjustmentRequestRefProduct;
  adjustment_type: AdjustmentRequestType;
  quantity: string;
  quantity_delta: string;
  system_on_hand_at_request: string;
  system_reserved_at_request: string;
  expected_on_hand_after: string;
  reason_code: AdjustmentRequestReasonCode;
  notes: string | null;
  status: AdjustmentRequestStatus;
  requested_by: AdjustmentRequestRefUser;
  submitted_at: string;
  reviewed_by: AdjustmentRequestRefUser | null;
  reviewed_at: string | null;
  decision_notes: string | null;
  stock_adjustment_id: string | null;
  ledger_entry_id: string | null;
  created_at: string;
  updated_at: string;
  replayed?: boolean;
}

export interface PaginatedAdjustmentRequests {
  items: AdjustmentRequestItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AdjustmentRequestFilters {
  company_id?: string;
  warehouse_id?: string;
  product_id?: string;
  status?: string;
  reason_code?: string;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface AdjustmentRequestCreatePayload {
  company_id?: string;
  warehouse_id: string;
  product_id: string;
  adjustment_type: AdjustmentRequestType;
  quantity: string;
  reason_code: AdjustmentRequestReasonCode;
  notes?: string;
}
