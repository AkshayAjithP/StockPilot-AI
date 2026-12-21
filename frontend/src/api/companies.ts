import { apiRequest } from "./client";
import type { CompanyFilters, CompanyPayload, ManagedCompany } from "../types/companies";

export function listCompaniesRequest(filters: CompanyFilters = {}): Promise<ManagedCompany[]> {
  const params = new URLSearchParams();
  if (filters.search && filters.search.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.is_active === "active") {
    params.set("is_active", "true");
  } else if (filters.is_active === "inactive") {
    params.set("is_active", "false");
  }
  const query = params.toString();
  return apiRequest<ManagedCompany[]>(`/api/v1/companies${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function getCompanyDetailsRequest(companyId: string): Promise<ManagedCompany> {
  return apiRequest<ManagedCompany>(`/api/v1/companies/${companyId}`, {
    method: "GET",
  });
}

export function createCompanyRequest(payload: CompanyPayload): Promise<ManagedCompany> {
  return apiRequest<ManagedCompany>("/api/v1/companies", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateCompanyRequest(
  companyId: string,
  payload: CompanyPayload
): Promise<ManagedCompany> {
  return apiRequest<ManagedCompany>(`/api/v1/companies/${companyId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateCompanyStatusRequest(
  companyId: string,
  isActive: boolean
): Promise<ManagedCompany> {
  return apiRequest<ManagedCompany>(`/api/v1/companies/${companyId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}

export interface CompanyDeletionResult {
  deleted_company_id: string;
  deleted_company_code: string;
  deleted_company_name: string;
  audit_id: string;
  result: string;
  deleted_counts: Record<string, number>;
  created_at: string;
}

export function deleteCompanyRequest(
  companyId: string,
  confirmationName: string
): Promise<CompanyDeletionResult> {
  return apiRequest<CompanyDeletionResult>(`/api/v1/companies/${companyId}`, {
    method: "DELETE",
    body: JSON.stringify({ confirmation_name: confirmationName }),
    includeCsrf: true,
  });
}
