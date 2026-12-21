import type { StockLedgerItem } from "./inventory";

export interface CurrencyTotal {
  currency_code: string;
  amount: string;
}

export interface PaginatedReport<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  date_from?: string | null;
  date_to?: string | null;
  generated_at: string;
}

export interface TimeSeriesPoint {
  period: string;
  incoming_qty: string;
  outgoing_qty: string;
  net_qty: string;
  order_count: number;
  quantity: string;
}

export interface WarehouseBreakdown {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  product_count: number;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
  low_stock_count: number;
  out_of_stock_count: number;
}

export interface CategoryBreakdown {
  category_id: string;
  category_code: string;
  category_name: string;
  product_count: number;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
}

export interface TopProductMetric {
  product_id: string;
  sku: string;
  product_name: string;
  unit_of_measure: string;
  quantity: string;
  currency_code?: string | null;
  value?: string | null;
}

export interface LowStockItem {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  category_name: string;
  unit_of_measure: string;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
  low_stock_threshold: string;
  suggested_replenishment_qty?: string | null;
  stock_status: "LOW_STOCK" | "OUT_OF_STOCK";
}

export interface OverviewReport {
  date_from: string;
  date_to: string;
  generated_at: string;
  total_products: number;
  total_warehouses: number;
  total_on_hand_qty: string;
  total_reserved_qty: string;
  total_available_qty: string;
  total_incoming_qty: string;
  low_stock_count: number;
  out_of_stock_count: number;
  open_purchase_orders: number;
  outstanding_sales_orders: number;
  transfers_in_transit_count: number;
  transfers_in_transit_qty: string;
  stock_movements_over_time: TimeSeriesPoint[];
  purchase_activity_over_time: TimeSeriesPoint[];
  sales_activity_over_time: TimeSeriesPoint[];
  transfer_activity_over_time: TimeSeriesPoint[];
  warehouse_distribution: WarehouseBreakdown[];
  top_purchased_products: TopProductMetric[];
  top_fulfilled_sales_products: TopProductMetric[];
  low_stock_products: LowStockItem[];
}

export interface InventorySummaryReport {
  generated_at: string;
  total_active_products: number;
  total_warehouses: number;
  total_on_hand_qty: string;
  total_reserved_qty: string;
  total_available_qty: string;
  total_incoming_qty: string;
  total_inventory_value?: string | null;
  valuation_available: boolean;
  valuation_note: string;
  low_stock_count: number;
  out_of_stock_count: number;
  warehouse_breakdown: WarehouseBreakdown[];
  category_breakdown: CategoryBreakdown[];
}

export interface CurrentStockItem {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  category_id: string;
  category_name: string;
  unit_of_measure: string;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
  low_stock_threshold: string;
  stock_status: "IN_STOCK" | "LOW_STOCK" | "OUT_OF_STOCK";
}

export interface MovementSummaryGroup {
  group_key: string;
  label: string;
  opening_balance?: string | null;
  total_incoming_qty: string;
  total_outgoing_qty: string;
  net_change: string;
  closing_balance?: string | null;
  entry_count: number;
}

export interface StockMovementItem {
  id: string;
  transaction_date: string;
  movement_type: string;
  reference_type: string;
  reference_label: string;
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  unit_of_measure: string;
  quantity_delta: string;
  previous_on_hand: string;
  new_on_hand: string;
  performed_by_name: string;
}

export interface StockMovementReport {
  date_from: string;
  date_to: string;
  group_by: "day" | "week" | "month" | "product" | "warehouse";
  generated_at: string;
  opening_balance: string;
  total_incoming_qty: string;
  total_outgoing_qty: string;
  closing_balance: string;
  groups: MovementSummaryGroup[];
  items: StockMovementItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface PurchaseSummaryReport {
  date_from: string;
  date_to: string;
  generated_at: string;
  total_purchase_orders: number;
  draft_orders: number;
  submitted_orders: number;
  approved_orders: number;
  partially_received_orders: number;
  fully_received_orders: number;
  cancelled_orders: number;
  ordered_values_by_currency: CurrencyTotal[];
  total_ordered_qty: string;
  total_received_accepted_qty: string;
  total_rejected_qty: string;
  outstanding_qty: string;
  accepted_receipt_values_by_currency: CurrencyTotal[];
  activity_over_time: TimeSeriesPoint[];
}

export interface PurchaseOrderReportItem {
  id: string;
  po_number: string;
  supplier_id: string;
  supplier_name: string;
  warehouse_id: string;
  warehouse_name: string;
  po_date: string;
  expected_delivery_date?: string | null;
  status: string;
  currency_code: string;
  ordered_amount: string;
  ordered_qty: string;
  received_accepted_qty: string;
  outstanding_qty: string;
}

export interface SupplierPurchaseReportItem {
  supplier_id: string;
  supplier_code: string;
  supplier_name: string;
  purchase_order_count: number;
  currency_code: string;
  total_ordered_value: string;
  total_accepted_received_value: string;
  outstanding_qty: string;
  last_purchase_date?: string | null;
}

export interface ProductPurchaseHistoryItem {
  po_line_id: string;
  product_id: string;
  sku: string;
  product_name: string;
  supplier_id: string;
  supplier_name: string;
  po_number: string;
  po_date: string;
  warehouse_name: string;
  ordered_qty: string;
  accepted_received_qty: string;
  rejected_qty: string;
  unit_purchase_price: string;
  currency_code: string;
  receipt_status: string;
}

export interface GoodsReceiptReportItem {
  id: string;
  receipt_number: string;
  po_number: string;
  supplier_name: string;
  warehouse_name: string;
  receipt_date: string;
  accepted_qty: string;
  rejected_qty: string;
  received_by_name: string;
  status: string;
}

export interface SalesSummaryReport {
  date_from: string;
  date_to: string;
  generated_at: string;
  total_sales_orders: number;
  draft_orders: number;
  submitted_orders: number;
  approved_orders: number;
  partially_fulfilled_orders: number;
  fully_fulfilled_orders: number;
  cancelled_orders: number;
  ordered_values_by_currency: CurrencyTotal[];
  fulfilled_values_by_currency: CurrencyTotal[];
  total_ordered_qty: string;
  total_fulfilled_qty: string;
  outstanding_fulfilment_qty: string;
  activity_over_time: TimeSeriesPoint[];
}

export interface SalesOrderReportItem {
  id: string;
  so_number: string;
  customer_id: string;
  customer_name: string;
  warehouse_id: string;
  warehouse_name: string;
  order_date: string;
  requested_delivery_date?: string | null;
  status: string;
  currency_code: string;
  ordered_amount: string;
  ordered_qty: string;
  fulfilled_qty: string;
  outstanding_qty: string;
}

export interface CustomerSalesReportItem {
  customer_id: string;
  customer_code: string;
  customer_name: string;
  sales_order_count: number;
  currency_code: string;
  total_ordered_value: string;
  total_fulfilled_value: string;
  last_order_date?: string | null;
}

export interface ProductSalesReportItem {
  product_id: string;
  sku: string;
  product_name: string;
  unit_of_measure: string;
  currency_code: string;
  quantity_ordered: string;
  quantity_fulfilled: string;
  outstanding_qty: string;
  ordered_sales_value: string;
  fulfilled_sales_value: string;
  average_selling_price?: string | null;
}

export interface GoodsIssueReportItem {
  id: string;
  gi_line_id: string;
  issue_number: string;
  so_number: string;
  customer_name: string;
  warehouse_name: string;
  issue_date: string;
  product_id: string;
  sku: string;
  product_name: string;
  issued_qty: string;
  issued_by_name: string;
}

export interface TransferSummaryReport {
  date_from: string;
  date_to: string;
  generated_at: string;
  total_transfers: number;
  draft_transfers: number;
  submitted_transfers: number;
  approved_transfers: number;
  partially_received_transfers: number;
  fully_received_transfers: number;
  cancelled_transfers: number;
  total_dispatched_qty: string;
  total_accepted_received_qty: string;
  total_rejected_qty: string;
  outstanding_in_transit_qty: string;
  activity_over_time: TimeSeriesPoint[];
}

export interface TransferOrderReportItem {
  id: string;
  transfer_number: string;
  source_warehouse_id: string;
  source_warehouse_name: string;
  destination_warehouse_id: string;
  destination_warehouse_name: string;
  transfer_date: string;
  expected_arrival_date?: string | null;
  status: string;
  product_count: number;
  dispatched_qty: string;
  received_accepted_qty: string;
  rejected_qty: string;
  outstanding_qty: string;
}

export interface TransferInTransitReportItem {
  transfer_id: string;
  transfer_number: string;
  source_warehouse_name: string;
  destination_warehouse_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  unit_of_measure: string;
  dispatched_qty: string;
  accepted_received_qty: string;
  rejected_qty: string;
  remaining_in_transit_qty: string;
  dispatch_date?: string | null;
  expected_arrival_date?: string | null;
}

export interface TransferHistoryReportItem {
  event_id: string;
  event_type: "DISPATCH" | "RECEIPT";
  document_number: string;
  transfer_number: string;
  source_warehouse_name: string;
  destination_warehouse_name: string;
  event_date: string;
  total_qty: string;
  accepted_qty?: string | null;
  rejected_qty?: string | null;
  actor_name: string;
  notes?: string | null;
}

export interface StockValuationReport {
  generated_at: string;
  available: boolean;
  costing_method?: string | null;
  total_valuation?: string | null;
  currency_code?: string | null;
  explanation: string;
  required_costing_data: string[];
  total_active_products: number;
  total_on_hand_qty: string;
  warehouse_stock_context: WarehouseBreakdown[];
}

export type StockLedgerReportResponse = {
  items: StockLedgerItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

export type ReportDatePreset =
  | "current_month"
  | "last_7_days"
  | "last_30_days"
  | "last_90_days"
  | "current_year"
  | "custom";

export interface ReportFilterState {
  preset: ReportDatePreset;
  date_from: string;
  date_to: string;
  company_id: string;
  warehouse_id: string;
  category_id: string;
  product_id: string;
  supplier_id: string;
  customer_id: string;
  movement_type: string;
  stock_status: string;
  order_status: string;
  search: string;
  group_by: "day" | "week" | "month" | "product" | "warehouse";
}
