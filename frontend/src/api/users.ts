import { apiRequest } from "./client";
import type {
  CreateUserPayload,
  ManagedUser,
  UpdateUserStatusPayload,
} from "../types/users";

export function listUsersRequest(): Promise<ManagedUser[]> {
  return apiRequest<ManagedUser[]>("/api/v1/users", {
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
