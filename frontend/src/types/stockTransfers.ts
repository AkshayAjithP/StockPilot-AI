export type TransferStatus =
  | "DRAFT"
  | "SUBMITTED"
  | "APPROVED"
  | "PARTIALLY_RECEIVED"
  | "FULLY_RECEIVED"
  | "CANCELLED";

export interface TRRefUser {
  id: string;
  full_name: string;
  email: string;
}

export interface TRRefWarehouse {
  id: string;
  code: string;
  name: string;
}

export interface TRRefProduct {
  id: string;
  sku: string;
  name: string;
  unit_of_measure: string;
}

export interface StockTransferLine {
  id: string;
  line_number: number;
  product: TRRefProduct;
  uom: string;
  requested_qty: string;
  approved_qty: string;
  dispatched_qty: string;
  received_accepted_qty: string;
  received_rejected_qty: string;
  outstanding_dispatch_qty: string;
  in_transit_qty: string;
  remarks: string | null;
}

export interface StockTransferHistoryItem {
  id: string;
  action: string;
  from_status: string | null;
  to_status: string;
  actor: TRRefUser;
  remarks: string | null;
  created_at: string;
}

export interface StockTransferDispatchLine {
  id: string;
  transfer_line_id: string;
  product: TRRefProduct;
  dispatched_qty: string;
  ledger_entry_id: string | null;
}

export interface StockTransferDispatch {
  id: string;
  transfer_id: string;
  transfer_number: string;
  dispatch_number: string;
  dispatch_date: string;
  dispatched_by: TRRefUser;
  notes: string | null;
  override_used: boolean;
  override_reason: string | null;
  created_at: string;
  lines: StockTransferDispatchLine[];
  replayed?: boolean;
}

export interface StockTransferReceiptLine {
  id: string;
  transfer_line_id: string;
  product: TRRefProduct;
  accepted_qty: string;
  rejected_qty: string;
  rejection_reason: string | null;
  remarks: string | null;
  ledger_entry_id: string | null;
}

export interface StockTransferReceipt {
  id: string;
  company_id: string;
  transfer_id: string;
  transfer_number: string;
  destination_warehouse: TRRefWarehouse;
  receipt_number: string;
  receipt_date: string;
  received_by: TRRefUser;
  notes: string | null;
  posted_at: string;
  created_at: string;
  lines: StockTransferReceiptLine[];
  replayed?: boolean;
}

export interface StockTransferListItem {
  id: string;
  company_id: string;
  transfer_number: string;
  source_warehouse: TRRefWarehouse;
  destination_warehouse: TRRefWarehouse;
  transfer_date: string;
  expected_arrival_date: string | null;
  status: TransferStatus;
  reason: string | null;
  total_requested_qty: string;
  total_approved_qty: string;
  total_dispatched_qty: string;
  total_received_qty: string;
  total_in_transit_qty: string;
  line_count: number;
  created_by: TRRefUser;
  approved_by: TRRefUser | null;
  created_at: string;
  updated_at: string;
}

export interface StockTransferDetail extends StockTransferListItem {
  notes: string | null;
  cancel_reason: string | null;
  submitted_by: TRRefUser | null;
  submitted_at: string | null;
  approved_at: string | null;
  dispatched_by: TRRefUser | null;
  dispatched_at: string | null;
  received_by: TRRefUser | null;
  received_at: string | null;
  cancelled_by: TRRefUser | null;
  cancelled_at: string | null;
  lines: StockTransferLine[];
  history: StockTransferHistoryItem[];
  dispatches: StockTransferDispatch[];
  receipts: StockTransferReceipt[];
}

export interface InTransitItem {
  transfer_id: string;
  transfer_number: string;
  transfer_line_id: string;
  source_warehouse: TRRefWarehouse;
  destination_warehouse: TRRefWarehouse;
  product: TRRefProduct;
  dispatched_qty: string;
  received_accepted_qty: string;
  received_rejected_qty: string;
  in_transit_qty: string;
  dispatched_at: string | null;
  expected_arrival_date: string | null;
}

export interface PaginatedTransferResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
