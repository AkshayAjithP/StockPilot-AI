import { apiRequest } from "./client";
import type { PaginatedResult, PaginationParams } from "../types/pagination";
import type { Product, ProductFilters, ProductPayload } from "../types/products";

export function listProductsPaginatedRequest(
  filters: ProductFilters & PaginationParams = {}
): Promise<PaginatedResult<Product>> {
  const params = new URLSearchParams();
  if (filters.search && filters.search.trim()) params.set("search", filters.search.trim());
  if (filters.category_id && filters.category_id !== "all") params.set("category_id", filters.category_id);
  if (filters.company_id && filters.company_id !== "all") params.set("company_id", filters.company_id);
  if (filters.is_active === "active") params.set("is_active", "true");
  else if (filters.is_active === "inactive") params.set("is_active", "false");
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));
  if (filters.sort_by) params.set("sort_by", filters.sort_by);
  if (filters.sort_dir) params.set("sort_dir", filters.sort_dir);
  const query = params.toString();
  return apiRequest<PaginatedResult<Product>>(`/api/v1/products/paginated${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function listProductsRequest(filters: ProductFilters = {}): Promise<Product[]> {
  const params = new URLSearchParams();
  if (filters.search && filters.search.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.category_id && filters.category_id !== "all") {
    params.set("category_id", filters.category_id);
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
  return apiRequest<Product[]>(`/api/v1/products${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function createProductRequest(payload: ProductPayload): Promise<Product> {
  return apiRequest<Product>("/api/v1/products", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateProductRequest(
  productId: string,
  payload: ProductPayload
): Promise<Product> {
  return apiRequest<Product>(`/api/v1/products/${productId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function generateSkuRequest(
  categoryId?: string,
  companyId?: string
): Promise<{ sku: string }> {
  return apiRequest<{ sku: string }>("/api/v1/products/generate-sku", {
    method: "POST",
    body: JSON.stringify({
      category_id: categoryId || null,
      company_id: companyId || null,
    }),
    includeCsrf: true,
  });
}

export function updateProductStatusRequest(
  productId: string,
  isActive: boolean
): Promise<Product> {
  return apiRequest<Product>(`/api/v1/products/${productId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}
