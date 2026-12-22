import { apiRequest } from "./client";

export interface ValuationBalanceItem {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  product_id: string;
  product_sku: string;
  product_name: string;
  on_hand_qty: string;
  average_unit_cost: string | null;
  total_value: string | null;
  currency: string;
  is_valued: boolean;
}

export interface WarehouseValuationItem {
  warehouse_id: string;
  warehouse_code: string;
  warehouse_name: string;
  total_value: string;
  valued_items: number;
  unvalued_items: number;
  currency: string;
}

export interface ValuationSummary {
  currency: string;
  total_inventory_value: string;
  total_cogs: string;
  valued_sku_count: number;
  unvalued_sku_count: number;
  warehouses: WarehouseValuationItem[];
  items: ValuationBalanceItem[];
}

export interface ValuationMovement {
  id: string;
  warehouse_code: string;
  product_sku: string;
  product_name: string;
  movement_type: string;
  quantity: string;
  unit_cost: string;
  total_value: string;
  currency: string;
  source_reference: string | null;
  created_at: string;
}

export interface PaginatedValuationMovements {
  items: ValuationMovement[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export function fetchValuationSummary(params?: {
  company_id?: string;
  warehouse_id?: string;
}): Promise<ValuationSummary> {
  const sp = new URLSearchParams();
  if (params?.company_id && params.company_id !== "all") sp.set("company_id", params.company_id);
  if (params?.warehouse_id && params.warehouse_id !== "all") sp.set("warehouse_id", params.warehouse_id);
  const q = sp.toString();
  return apiRequest<ValuationSummary>(`/api/v1/valuation/summary${q ? `?${q}` : ""}`);
}

export function fetchValuationMovements(
  page = 1,
  pageSize = 20,
  params?: { company_id?: string; warehouse_id?: string }
): Promise<PaginatedValuationMovements> {
  const sp = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  if (params?.company_id && params.company_id !== "all") sp.set("company_id", params.company_id);
  if (params?.warehouse_id && params.warehouse_id !== "all") sp.set("warehouse_id", params.warehouse_id);
  return apiRequest<PaginatedValuationMovements>(`/api/v1/valuation/movements?${sp.toString()}`);
}

export function setOpeningCostRequest(payload: {
  warehouse_id: string;
  product_id: string;
  unit_cost: string;
  currency?: string;
  notes?: string;
}): Promise<ValuationBalanceItem> {
  return apiRequest<ValuationBalanceItem>("/api/v1/valuation/opening-cost", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}
