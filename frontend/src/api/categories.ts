import { apiRequest } from "./client";
import type { Category, CategoryPayload } from "../types/categories";

export function listCategoriesRequest(): Promise<Category[]> {
  return apiRequest<Category[]>("/api/v1/categories", {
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
