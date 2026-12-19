import { apiRequest } from "./client";
import type { AuthResponse, LoginPayload } from "../types/auth";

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
