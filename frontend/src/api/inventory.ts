import { apiRequest } from "./client";
import type {
  InventoryBalanceItem,
  InventoryDetail,
  InventoryListFilters,
  InventoryReconciliationResult,
  InventorySummary,
  InventoryThresholdPayload,
  OpeningStockPayload,
  PaginatedResponse,
  ProductInventoryView,
  ReverseAdjustmentPayload,
  StockAdjustmentPayload,
  StockAdjustmentResult,
  StockLedgerFilters,
  StockLedgerItem,
  WarehouseInventoryView,
} from "../types/inventory";

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue;
    const str = String(value).trim();
    if (!str || str === "all") continue;
    search.set(key, str);
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export function getInventorySummary(params: {
  company_id?: string;
  warehouse_id?: string;
} = {}): Promise<InventorySummary> {
  const query = buildQuery({
    company_id: params.company_id,
    warehouse_id: params.warehouse_id,
  });
  return apiRequest<InventorySummary>(`/api/v1/inventory/summary${query}`, {
    method: "GET",
  });
}

export function listInventory(
  filters: InventoryListFilters = {}
): Promise<PaginatedResponse<InventoryBalanceItem>> {
  const query = buildQuery({
    company_id: filters.company_id,
    warehouse_id: filters.warehouse_id,
    product_id: filters.product_id,
    category_id: filters.category_id,
    stock_status: filters.stock_status,
    search: filters.search,
    page: filters.page,
    page_size: filters.page_size,
  });
  return apiRequest<PaginatedResponse<InventoryBalanceItem>>(
    `/api/v1/inventory${query}`,
    { method: "GET" }
  );
}

export function getProductInventory(
  productId: string,
  companyId?: string
): Promise<ProductInventoryView> {
  const query = buildQuery({ company_id: companyId });
  return apiRequest<ProductInventoryView>(
    `/api/v1/inventory/products/${encodeURIComponent(productId)}${query}`,
    { method: "GET" }
  );
}

export function getWarehouseInventory(
  warehouseId: string,
  filters: Omit<InventoryListFilters, "warehouse_id"> = {}
): Promise<WarehouseInventoryView> {
  const query = buildQuery({
    company_id: filters.company_id,
    product_id: filters.product_id,
    category_id: filters.category_id,
    stock_status: filters.stock_status,
    search: filters.search,
    page: filters.page,
    page_size: filters.page_size,
  });
  return apiRequest<WarehouseInventoryView>(
    `/api/v1/inventory/warehouses/${encodeURIComponent(warehouseId)}${query}`,
    { method: "GET" }
  );
}

export function getInventoryDetail(
  warehouseId: string,
  productId: string
): Promise<InventoryDetail> {
  return apiRequest<InventoryDetail>(
    `/api/v1/inventory/${encodeURIComponent(warehouseId)}/${encodeURIComponent(productId)}`,
    { method: "GET" }
  );
}

export function listStockLedger(
  filters: StockLedgerFilters = {}
): Promise<PaginatedResponse<StockLedgerItem>> {
  const query = buildQuery({
    company_id: filters.company_id,
    warehouse_id: filters.warehouse_id,
    product_id: filters.product_id,
    movement_type: filters.movement_type,
    reference_type: filters.reference_type,
    date_from: filters.date_from,
    date_to: filters.date_to,
    created_by: filters.created_by,
    search: filters.search,
    page: filters.page,
    page_size: filters.page_size,
  });
  return apiRequest<PaginatedResponse<StockLedgerItem>>(
    `/api/v1/inventory/ledger${query}`,
    { method: "GET" }
  );
}

export function listInventoryTransactions(
  filters: StockLedgerFilters = {}
): Promise<PaginatedResponse<StockLedgerItem>> {
  const query = buildQuery({
    company_id: filters.company_id,
    warehouse_id: filters.warehouse_id,
    product_id: filters.product_id,
    movement_type: filters.movement_type,
    reference_type: filters.reference_type,
    date_from: filters.date_from,
    date_to: filters.date_to,
    created_by: filters.created_by,
    search: filters.search,
    page: filters.page,
    page_size: filters.page_size,
  });
  return apiRequest<PaginatedResponse<StockLedgerItem>>(
    `/api/v1/inventory/transactions${query}`,
    { method: "GET" }
  );
}

export function createOpeningStock(
  payload: OpeningStockPayload,
  idempotencyKey?: string
): Promise<StockAdjustmentResult> {
  return apiRequest<StockAdjustmentResult>("/api/v1/inventory/opening-stock", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
    idempotencyKey,
  });
}

export function createStockAdjustment(
  payload: StockAdjustmentPayload,
  idempotencyKey?: string
): Promise<StockAdjustmentResult> {
  return apiRequest<StockAdjustmentResult>("/api/v1/inventory/adjustments", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
    idempotencyKey,
  });
}

export function reverseStockAdjustment(
  ledgerId: string,
  payload: ReverseAdjustmentPayload = {},
  idempotencyKey?: string
): Promise<StockAdjustmentResult> {
  return apiRequest<StockAdjustmentResult>(
    `/api/v1/inventory/adjustments/${encodeURIComponent(ledgerId)}/reverse`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      includeCsrf: true,
      idempotencyKey,
    }
  );
}

export function updateLowStockThreshold(
  warehouseId: string,
  productId: string,
  payload: InventoryThresholdPayload
): Promise<InventoryBalanceItem> {
  return apiRequest<InventoryBalanceItem>(
    `/api/v1/inventory/${encodeURIComponent(warehouseId)}/${encodeURIComponent(productId)}/threshold`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      includeCsrf: true,
    }
  );
}

export function getInventoryReconciliation(params: {
  company_id?: string;
  warehouse_id?: string;
} = {}): Promise<InventoryReconciliationResult> {
  const query = buildQuery({
    company_id: params.company_id,
    warehouse_id: params.warehouse_id,
  });
  return apiRequest<InventoryReconciliationResult>(
    `/api/v1/inventory/reconciliation${query}`,
    { method: "GET" }
  );
}
