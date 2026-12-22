import { apiRequest } from "./client";
import type { PaginatedResult, PaginationParams } from "../types/pagination";
import type {
  CreateUserPayload,
  ListUsersParams,
  ManagedUser,
  UpdateUserPayload,
  UpdateUserStatusPayload,
  UserManagementMetadata,
} from "../types/users";

export function listUsersPaginatedRequest(
  params: ListUsersParams & PaginationParams = {}
): Promise<PaginatedResult<ManagedUser>> {
  const query = new URLSearchParams();
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.role && params.role !== "all") query.set("role", params.role);
  if (params.company_id && params.company_id !== "all") query.set("company_id", params.company_id);
  if (params.is_active === "true" || params.is_active === "false") query.set("is_active", params.is_active);
  if (params.page) query.set("page", String(params.page));
  if (params.page_size) query.set("page_size", String(params.page_size));
  if (params.sort_by) query.set("sort_by", params.sort_by);
  if (params.sort_dir) query.set("sort_dir", params.sort_dir);
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<PaginatedResult<ManagedUser>>(`/api/v1/users/paginated${suffix}`, {
    method: "GET",
  });
}

export function getUserManagementMetadataRequest(): Promise<UserManagementMetadata> {
  return apiRequest<UserManagementMetadata>("/api/v1/users/metadata", {
    method: "GET",
  });
}

export function listUsersRequest(params: ListUsersParams = {}): Promise<ManagedUser[]> {
  const query = new URLSearchParams();
  if (params.search?.trim()) {
    query.set("search", params.search.trim());
  }
  if (params.role && params.role !== "all") {
    query.set("role", params.role);
  }
  if (params.company_id && params.company_id !== "all") {
    query.set("company_id", params.company_id);
  }
  if (params.is_active === "true" || params.is_active === "false") {
    query.set("is_active", params.is_active);
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<ManagedUser[]>(`/api/v1/users${suffix}`, {
    method: "GET",
  });
}

export function createUserRequest(payload: CreateUserPayload): Promise<ManagedUser> {
  return apiRequest<ManagedUser>("/api/v1/users", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateUserRequest(
  userId: string,
  payload: UpdateUserPayload
): Promise<ManagedUser> {
  return apiRequest<ManagedUser>(`/api/v1/users/${userId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateUserStatusRequest(
  userId: string,
  payload: UpdateUserStatusPayload
): Promise<ManagedUser> {
  return apiRequest<ManagedUser>(`/api/v1/users/${userId}/status`, {
    method: "PATCH",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}
