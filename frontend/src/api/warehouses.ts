import { apiRequest } from "./client";
import type { PaginatedResult, PaginationParams } from "../types/pagination";
import type { Warehouse, WarehousePayload } from "../types/warehouses";

export function listWarehousesPaginatedRequest(
  filters: { search?: string; company_id?: string; is_active?: "all" | "active" | "inactive" } & PaginationParams = {}
): Promise<PaginatedResult<Warehouse>> {
  const params = new URLSearchParams();
  if (filters.search && filters.search.trim()) params.set("search", filters.search.trim());
  if (filters.company_id && filters.company_id !== "all") params.set("company_id", filters.company_id);
  if (filters.is_active === "active") params.set("is_active", "true");
  else if (filters.is_active === "inactive") params.set("is_active", "false");
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));
  if (filters.sort_by) params.set("sort_by", filters.sort_by);
  if (filters.sort_dir) params.set("sort_dir", filters.sort_dir);
  const query = params.toString();
  return apiRequest<PaginatedResult<Warehouse>>(`/api/v1/warehouses/paginated${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function listWarehousesRequest(companyId?: string): Promise<Warehouse[]> {
  const query =
    companyId && companyId !== "all"
      ? `?company_id=${encodeURIComponent(companyId)}`
      : "";
  return apiRequest<Warehouse[]>(`/api/v1/warehouses${query}`, {
    method: "GET",
  });
}

export function createWarehouseRequest(payload: WarehousePayload): Promise<Warehouse> {
  return apiRequest<Warehouse>("/api/v1/warehouses", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateWarehouseRequest(
  warehouseId: string,
  payload: WarehousePayload
): Promise<Warehouse> {
  return apiRequest<Warehouse>(`/api/v1/warehouses/${warehouseId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateWarehouseStatusRequest(
  warehouseId: string,
  isActive: boolean
): Promise<Warehouse> {
  return apiRequest<Warehouse>(`/api/v1/warehouses/${warehouseId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}
