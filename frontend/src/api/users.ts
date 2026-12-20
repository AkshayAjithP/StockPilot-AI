import { apiRequest } from "./client";
import type {
  CreateUserPayload,
  ListUsersParams,
  ManagedUser,
  UpdateUserPayload,
  UpdateUserStatusPayload,
  UserManagementMetadata,
} from "../types/users";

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
