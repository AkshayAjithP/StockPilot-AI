export type MovementType =
  | "OPENING_STOCK"
  | "ADJUSTMENT_IN"
  | "ADJUSTMENT_OUT"
  | "GOODS_RECEIPT"
  | "TRANSFER_IN"
  | "TRANSFER_OUT"
  | "RESERVATION"
  | "RESERVATION_RELEASE"
  | "SALES_ISSUE"
  | "RETURN_IN"
  | "PURCHASE_RETURN"
  | "REVERSAL";

export type AdjustmentReasonCode =
  | "CYCLE_COUNT"
  | "DAMAGED"
  | "EXPIRED"
  | "FOUND"
  | "THEFT_LOSS"
  | "DATA_CORRECTION"
  | "REVERSAL";

export type AdjustmentType = "INCREASE" | "DECREASE";

export type AdjustmentStatus = "POSTED" | "REVERSED";

export type StockStatus = "in_stock" | "low_stock" | "out_of_stock";

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface UomTotal {
  unit_of_measure: string;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
}

export interface WarehouseStockSummary {
  warehouse_id: string;
  warehouse_name: string;
  warehouse_code: string;
  is_active: boolean;
  sku_count: number;
  low_stock_count: number;
  out_of_stock_count: number;
  totals_by_uom: UomTotal[];
}

export interface InventorySummary {
  total_products: number;
  stocked_sku_warehouse_pairs: number;
  low_stock_count: number;
  out_of_stock_count: number;
  active_warehouses: number;
  totals_by_uom: UomTotal[];
  warehouse_summaries: WarehouseStockSummary[];
}

export interface InventoryProductRef {
  id: string;
  name: string;
  sku: string;
  unit_of_measure: string;
  barcode?: string | null;
  category_id?: string | null;
  category_name?: string | null;
  is_active: boolean;
}

export interface InventoryWarehouseRef {
  id: string;
  name: string;
  code: string;
  is_active: boolean;
}

export interface InventoryUserRef {
  id: string;
  full_name: string;
  email: string;
}

export interface InventoryBalanceItem {
  id: string;
  company_id: string;
  warehouse_id: string;
  product_id: string;
  product: InventoryProductRef;
  warehouse: InventoryWarehouseRef;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  incoming_qty: string;
  low_stock_threshold: string | null;
  stock_status: StockStatus;
  opening_stock_recorded: boolean;
  updated_at: string;
}

export interface StockLedgerItem {
  id: string;
  company_id: string;
  warehouse_id: string;
  product_id: string;
  product: InventoryProductRef;
  warehouse: InventoryWarehouseRef;
  movement_type: MovementType;
  quantity_delta: string;
  previous_balance: string;
  new_balance: string;
  reference_type: string | null;
  reference_id: string | null;
  reference_label?: string | null;
  reason_code: AdjustmentReasonCode | string | null;
  remarks: string | null;
  transaction_date: string;
  created_at: string;
  created_by: string;
  created_by_user?: InventoryUserRef | null;
  reversal_of_ledger_id?: string | null;
  adjustment_status?: AdjustmentStatus | null;
}

export interface InventoryDetail extends InventoryBalanceItem {
  recent_movements: StockLedgerItem[];
}

export interface ProductInventoryView {
  product: InventoryProductRef;
  totals: UomTotal;
  items: InventoryBalanceItem[];
}

export interface WarehouseInventoryView {
  warehouse: InventoryWarehouseRef;
  totals_by_uom: UomTotal[];
  items: PaginatedResponse<InventoryBalanceItem>;
}

export interface OpeningStockPayload {
  company_id?: string;
  warehouse_id: string;
  product_id: string;
  quantity: string | number;
  transaction_date: string;
  remarks?: string | null;
}

export interface StockAdjustmentPayload {
  company_id?: string;
  warehouse_id: string;
  product_id: string;
  adjustment_type: AdjustmentType;
  quantity: string | number;
  reason_code: AdjustmentReasonCode;
  remarks?: string | null;
  transaction_date: string;
  reversal_of_ledger_id?: string | null;
}

export interface ReverseAdjustmentPayload {
  reason_code?: AdjustmentReasonCode;
  remarks?: string | null;
  transaction_date?: string;
}

export interface InventoryThresholdPayload {
  low_stock_threshold: string | number | null;
}

export interface StockAdjustmentResult {
  balance: InventoryBalanceItem;
  ledger_entry: StockLedgerItem;
  replayed?: boolean;
}

export interface InventoryListFilters {
  company_id?: string;
  warehouse_id?: string;
  product_id?: string;
  category_id?: string;
  stock_status?: "all" | StockStatus;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface StockLedgerFilters {
  company_id?: string;
  warehouse_id?: string;
  product_id?: string;
  movement_type?: "all" | MovementType;
  reference_type?: string;
  date_from?: string;
  date_to?: string;
  created_by?: string;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface InventoryReconciliationItem {
  warehouse_id: string;
  product_id: string;
  warehouse_code: string;
  product_sku: string;
  balance_on_hand: string;
  ledger_sum: string;
  difference: string;
  is_reconciled: boolean;
}

export interface InventoryReconciliationResult {
  checked_pairs: number;
  mismatched_count: number;
  items: InventoryReconciliationItem[];
}
