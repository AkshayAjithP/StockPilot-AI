import type { DiscountType } from "./purchaseOrders";

export type SOStatus =
  | "DRAFT"
  | "SUBMITTED"
  | "APPROVED"
  | "PARTIALLY_FULFILLED"
  | "FULLY_FULFILLED"
  | "CANCELLED";

export type GoodsIssueStatus = "POSTED" | "REVERSED";

export interface SORefUser {
  id: string;
  full_name: string;
  email: string;
}

export interface SORefCustomer {
  id: string;
  code: string;
  name: string;
  email: string | null;
  phone: string | null;
}

export interface SORefWarehouse {
  id: string;
  code: string;
  name: string;
}

export interface SORefProduct {
  id: string;
  sku: string;
  name: string;
  unit_of_measure: string;
}

export interface SalesOrderLine {
  id: string;
  line_number: number;
  product: SORefProduct;
  uom: string;
  ordered_qty: string;
  reserved_qty: string;
  fulfilled_qty: string;
  remaining_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  discount_amount: string;
  tax_percent: string;
  line_subtotal: string;
  tax_amount: string;
  line_total: string;
  notes: string | null;
}

export interface SalesOrderHistoryItem {
  id: string;
  action: string;
  from_status: string | null;
  to_status: string;
  actor: SORefUser;
  remarks: string | null;
  created_at: string;
}

export interface GoodsIssueLine {
  id: string;
  sales_order_line_id: string;
  product: SORefProduct;
  issued_qty: string;
  remarks: string | null;
  ledger_entry_id: string | null;
}

export interface GoodsIssue {
  id: string;
  company_id: string;
  sales_order_id: string;
  so_number: string;
  warehouse: SORefWarehouse;
  issue_number: string;
  issue_date: string;
  status: GoodsIssueStatus;
  notes: string | null;
  issued_by: SORefUser;
  posted_at: string;
  created_at: string;
  lines: GoodsIssueLine[];
  replayed?: boolean;
}

export interface SalesOrderListItem {
  id: string;
  company_id: string;
  so_number: string;
  customer: SORefCustomer;
  warehouse: SORefWarehouse;
  order_date: string;
  requested_delivery_date: string | null;
  currency_code: string;
  customer_reference: string | null;
  status: SOStatus;
  subtotal_amount: string;
  discount_amount: string;
  tax_amount: string;
  grand_total: string;
  total_ordered_qty: string;
  total_reserved_qty: string;
  total_fulfilled_qty: string;
  total_outstanding_qty: string;
  line_count: number;
  created_by: SORefUser;
  approved_by: SORefUser | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SalesOrderDetail extends SalesOrderListItem {
  notes: string | null;
  delivery_instructions: string | null;
  cancel_reason: string | null;
  submitted_by: SORefUser | null;
  submitted_at: string | null;
  cancelled_by: SORefUser | null;
  cancelled_at: string | null;
  insufficient_stock_override: boolean;
  override_reason: string | null;
  override_by: SORefUser | null;
  override_at: string | null;
  lines: SalesOrderLine[];
  history: SalesOrderHistoryItem[];
  goods_issues: GoodsIssue[];
  replayed?: boolean;
}

export interface SalesOrderLineInput {
  product_id: string;
  ordered_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  tax_percent: string;
  notes?: string | null;
}

export interface SalesOrderCreatePayload {
  company_id?: string | null;
  customer_id: string;
  warehouse_id: string;
  order_date: string;
  requested_delivery_date?: string | null;
  currency_code: string;
  customer_reference?: string | null;
  notes?: string | null;
  delivery_instructions?: string | null;
  lines: SalesOrderLineInput[];
}

export interface SalesOrderUpdatePayload {
  customer_id?: string;
  warehouse_id?: string;
  order_date?: string;
  requested_delivery_date?: string | null;
  currency_code?: string;
  customer_reference?: string | null;
  notes?: string | null;
  delivery_instructions?: string | null;
  lines?: SalesOrderLineInput[];
}

export interface SOApprovePayload {
  remarks?: string | null;
  insufficient_stock_override?: boolean;
  override_reason?: string | null;
}

export interface GoodsIssueLineInput {
  sales_order_line_id: string;
  issued_qty: string;
  remarks?: string | null;
  batch_number?: string | null;
  serial_numbers?: string[] | null;
  bin_id?: string | null;
}

export interface GoodsIssueCreatePayload {
  sales_order_id?: string;
  issue_date?: string | null;
  notes?: string | null;
  lines: GoodsIssueLineInput[];
}

export interface PaginatedSOResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface SalesHistorySummary {
  so_count: number;
  total_amount: string;
  currency_code: string;
  items: SalesOrderListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface ProductSalesHistoryItem {
  sales_order_id: string;
  so_number: string;
  order_date: string;
  status: SOStatus;
  customer: SORefCustomer;
  warehouse: SORefWarehouse;
  currency_code: string;
  ordered_qty: string;
  fulfilled_qty: string;
  unit_price: string;
  line_total: string;
}

export interface ReservationReconciliationItem {
  company_id: string;
  warehouse_id: string;
  product_id: string;
  warehouse_code: string;
  product_sku: string;
  balance_reserved_qty: string;
  so_reserved_qty: string;
  difference: string;
  is_reconciled: boolean;
}

export interface ReservationReconciliationResult {
  checked_pairs: number;
  mismatched_count: number;
  items: ReservationReconciliationItem[];
}
