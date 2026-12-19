import { apiRequest } from "./client";
import type { Warehouse, WarehousePayload } from "../types/warehouses";

export function listWarehousesRequest(): Promise<Warehouse[]> {
  return apiRequest<Warehouse[]>("/api/v1/warehouses", {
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
