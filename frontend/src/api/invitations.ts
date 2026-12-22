import { apiRequest } from "./client";

export interface Invitation {
  id: string;
  email: string;
  role: string;
  company_id: string;
  company_name: string | null;
  invited_by_id: string;
  invited_by_name: string | null;
  assigned_warehouse_ids: string[];
  status: "PENDING" | "ACCEPTED" | "REVOKED" | "EXPIRED";
  delivery_status: "PENDING" | "SENT" | "FAILED";
  delivery_error: string | null;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  last_sent_at: string | null;
  created_at: string;
}

export interface CreateInvitationPayload {
  email: string;
  role: string;
  company_id?: string | null;
  assigned_warehouse_ids?: string[];
}

export interface InvitationValidateResponse {
  valid: boolean;
  email: string;
  role: string;
  company_name: string;
  expires_at: string;
}

export function listInvitationsRequest(status?: string): Promise<Invitation[]> {
  const qs = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<Invitation[]>(`/api/v1/invitations${qs}`, { method: "GET" });
}

export function createInvitationRequest(payload: CreateInvitationPayload): Promise<Invitation> {
  return apiRequest<Invitation>("/api/v1/invitations", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function resendInvitationRequest(invitationId: string): Promise<Invitation> {
  return apiRequest<Invitation>(`/api/v1/invitations/${invitationId}/resend`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function revokeInvitationRequest(invitationId: string): Promise<Invitation> {
  return apiRequest<Invitation>(`/api/v1/invitations/${invitationId}/revoke`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function validateInvitationTokenRequest(token: string): Promise<InvitationValidateResponse> {
  return apiRequest<InvitationValidateResponse>(
    `/api/v1/invitations/validate?token=${encodeURIComponent(token)}`,
    { method: "GET" }
  );
}

export function acceptInvitationRequest(payload: {
  token: string;
  full_name: string;
  new_password: string;
  confirm_password: string;
}): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/v1/invitations/accept", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function forgotPasswordRequest(email: string): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/v1/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function resetPasswordRequest(payload: {
  token: string;
  new_password: string;
  confirm_password: string;
}): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/v1/auth/reset-password", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
