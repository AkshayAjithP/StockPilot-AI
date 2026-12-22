export type POStatus =
  | "DRAFT"
  | "SUBMITTED"
  | "APPROVED"
  | "PARTIALLY_RECEIVED"
  | "FULLY_RECEIVED"
  | "CANCELLED";

export type DiscountType = "NONE" | "PERCENT" | "AMOUNT";

export type GoodsReceiptStatus = "POSTED" | "REVERSED";

export interface PORefUser {
  id: string;
  full_name: string;
  email: string;
}

export interface PORefSupplier {
  id: string;
  code: string;
  name: string;
  email: string | null;
  phone: string | null;
}

export interface PORefWarehouse {
  id: string;
  code: string;
  name: string;
}

export interface PORefProduct {
  id: string;
  sku: string;
  name: string;
  unit_of_measure: string;
}

export interface PurchaseOrderLine {
  id: string;
  line_number: number;
  product: PORefProduct;
  uom: string;
  ordered_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  discount_amount: string;
  tax_percent: string;
  line_subtotal: string;
  tax_amount: string;
  line_total: string;
  received_accepted_qty: string;
  received_rejected_qty: string;
  remaining_qty: string;
  notes: string | null;
}

export interface PurchaseOrderHistoryItem {
  id: string;
  action: string;
  from_status: string | null;
  to_status: string;
  actor: PORefUser;
  remarks: string | null;
  created_at: string;
}

export interface GoodsReceiptLine {
  id: string;
  purchase_order_line_id: string;
  product: PORefProduct;
  accepted_qty: string;
  rejected_qty: string;
  rejection_reason: string | null;
  remarks: string | null;
  ledger_entry_id: string | null;
}

export interface GoodsReceipt {
  id: string;
  company_id: string;
  purchase_order_id: string;
  po_number: string;
  warehouse: PORefWarehouse;
  receipt_number: string;
  receipt_date: string;
  status: GoodsReceiptStatus;
  notes: string | null;
  received_by: PORefUser;
  over_receive_override: boolean;
  over_receive_reason: string | null;
  override_by: PORefUser | null;
  override_at: string | null;
  created_at: string;
  lines: GoodsReceiptLine[];
  replayed?: boolean;
}

export interface PurchaseOrderListItem {
  id: string;
  company_id: string;
  po_number: string;
  supplier: PORefSupplier;
  warehouse: PORefWarehouse;
  po_date: string;
  expected_delivery_date: string | null;
  currency_code: string;
  status: POStatus;
  subtotal_amount: string;
  discount_amount: string;
  tax_amount: string;
  grand_total: string;
  total_ordered_qty: string;
  total_received_qty: string;
  total_outstanding_qty: string;
  line_count: number;
  created_by: PORefUser;
  approved_by: PORefUser | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PurchaseOrderDetail extends PurchaseOrderListItem {
  notes: string | null;
  terms: string | null;
  cancel_reason: string | null;
  submitted_by: PORefUser | null;
  submitted_at: string | null;
  cancelled_by: PORefUser | null;
  cancelled_at: string | null;
  lines: PurchaseOrderLine[];
  history: PurchaseOrderHistoryItem[];
  goods_receipts: GoodsReceipt[];
}

export interface PurchaseOrderLineInput {
  product_id: string;
  ordered_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  tax_percent: string;
  notes?: string | null;
}

export interface PurchaseOrderCreatePayload {
  company_id?: string | null;
  supplier_id: string;
  warehouse_id: string;
  po_date: string;
  expected_delivery_date?: string | null;
  currency_code: string;
  notes?: string | null;
  terms?: string | null;
  lines: PurchaseOrderLineInput[];
}

export interface PurchaseOrderUpdatePayload {
  supplier_id?: string;
  warehouse_id?: string;
  po_date?: string;
  expected_delivery_date?: string | null;
  currency_code?: string;
  notes?: string | null;
  terms?: string | null;
  lines?: PurchaseOrderLineInput[];
}

export interface GoodsReceiptLineInput {
  purchase_order_line_id: string;
  accepted_qty: string;
  rejected_qty: string;
  rejection_reason?: string | null;
  remarks?: string | null;
  batch_number?: string | null;
  manufacturing_date?: string | null;
  expiry_date?: string | null;
  serial_numbers?: string[] | null;
  bin_id?: string | null;
}

export interface GoodsReceiptCreatePayload {
  receipt_date?: string | null;
  notes?: string | null;
  lines: GoodsReceiptLineInput[];
  over_receive_override?: boolean;
  over_receive_reason?: string | null;
}

export interface PaginatedPOResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface POListFilters {
  company_id?: string;
  search?: string;
  status?: POStatus | "";
  supplier_id?: string;
  warehouse_id?: string;
  product_id?: string;
  po_date_from?: string;
  po_date_to?: string;
  has_outstanding?: boolean;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export interface PurchaseHistorySummary {
  po_count: number;
  total_amount: string;
  currency_code: string;
  items: PurchaseOrderListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface ProductPriceHistoryItem {
  purchase_order_id: string;
  po_number: string;
  po_date: string;
  status: POStatus;
  supplier: PORefSupplier;
  warehouse: PORefWarehouse;
  currency_code: string;
  ordered_qty: string;
  unit_price: string;
  line_total: string;
  received_accepted_qty: string;
  received_rejected_qty: string;
}

export interface IncomingReconciliationItem {
  company_id: string;
  warehouse_id: string;
  product_id: string;
  warehouse_code: string;
  product_sku: string;
  balance_incoming_qty: string;
  po_outstanding_qty: string;
  difference: string;
  is_reconciled: boolean;
}

export interface IncomingReconciliationResult {
  checked_pairs: number;
  mismatched_count: number;
  items: IncomingReconciliationItem[];
}
