import { apiRequest } from "./client";
import type { Category, CategoryPayload } from "../types/categories";
import type { PaginatedResult, PaginationParams } from "../types/pagination";

export function listCategoriesPaginatedRequest(
  filters: { search?: string; company_id?: string; is_active?: "all" | "active" | "inactive" } & PaginationParams = {}
): Promise<PaginatedResult<Category>> {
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
  return apiRequest<PaginatedResult<Category>>(`/api/v1/categories/paginated${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function listCategoriesRequest(companyId?: string): Promise<Category[]> {
  const query =
    companyId && companyId !== "all"
      ? `?company_id=${encodeURIComponent(companyId)}`
      : "";
  return apiRequest<Category[]>(`/api/v1/categories${query}`, {
    method: "GET",
  });
}

export function createCategoryRequest(payload: CategoryPayload): Promise<Category> {
  return apiRequest<Category>("/api/v1/categories", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateCategoryRequest(
  categoryId: string,
  payload: CategoryPayload
): Promise<Category> {
  return apiRequest<Category>(`/api/v1/categories/${categoryId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateCategoryStatusRequest(
  categoryId: string,
  isActive: boolean
): Promise<Category> {
  return apiRequest<Category>(`/api/v1/categories/${categoryId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}
