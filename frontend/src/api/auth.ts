import { apiRequest } from "./client";
import type {
  ActiveSessionsListResponse,
  AuthResponse,
  ChangePasswordPayload,
  LoginPayload,
  RevokeOtherSessionsResponse,
  RevokeSessionResponse,
  UpdateUsernamePayload,
} from "../types/auth";

export function loginRequest(payload: LoginPayload): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchCurrentUser(): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/me", {
    method: "GET",
  });
}

export function logoutRequest(): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/v1/auth/logout", {
    method: "POST",
    includeCsrf: true,
  });
}

export function updateUsernameRequest(payload: UpdateUsernamePayload): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/me/username", {
    method: "PATCH",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function changePasswordRequest(payload: ChangePasswordPayload): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/v1/auth/change-password", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function listActiveSessionsRequest(): Promise<ActiveSessionsListResponse> {
  return apiRequest<ActiveSessionsListResponse>("/api/v1/auth/sessions", {
    method: "GET",
  });
}

export function revokeSessionRequest(sessionId: string): Promise<RevokeSessionResponse> {
  return apiRequest<RevokeSessionResponse>(`/api/v1/auth/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    includeCsrf: true,
  });
}

export function revokeOtherSessionsRequest(): Promise<RevokeOtherSessionsResponse> {
  return apiRequest<RevokeOtherSessionsResponse>("/api/v1/auth/sessions/revoke-others", {
    method: "POST",
    includeCsrf: true,
  });
}
