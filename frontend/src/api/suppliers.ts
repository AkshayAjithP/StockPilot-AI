import { apiRequest } from "./client";
import type { Supplier, SupplierFilters, SupplierPayload } from "../types/suppliers";

export function listSuppliersRequest(filters: SupplierFilters = {}): Promise<Supplier[]> {
  const params = new URLSearchParams();
  if (filters.search && filters.search.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.company_id && filters.company_id !== "all") {
    params.set("company_id", filters.company_id);
  }
  if (filters.is_active === "active") {
    params.set("is_active", "true");
  } else if (filters.is_active === "inactive") {
    params.set("is_active", "false");
  }
  const query = params.toString();
  return apiRequest<Supplier[]>(`/api/v1/suppliers${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function createSupplierRequest(payload: SupplierPayload): Promise<Supplier> {
  return apiRequest<Supplier>("/api/v1/suppliers", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateSupplierRequest(
  supplierId: string,
  payload: SupplierPayload
): Promise<Supplier> {
  return apiRequest<Supplier>(`/api/v1/suppliers/${supplierId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateSupplierStatusRequest(
  supplierId: string,
  isActive: boolean
): Promise<Supplier> {
  return apiRequest<Supplier>(`/api/v1/suppliers/${supplierId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}
