import { apiRequest } from "./client";
import type {
  CompanySettings,
  CompanySettingsUpdatePayload,
} from "../types/settings";

export function getCompanySettingsRequest(
  companyId?: string
): Promise<CompanySettings> {
  const qs =
    companyId && companyId.trim()
      ? `?company_id=${encodeURIComponent(companyId.trim())}`
      : "";
  return apiRequest<CompanySettings>(`/api/v1/settings/company${qs}`, {
    method: "GET",
  });
}

export function updateCompanySettingsRequest(
  payload: CompanySettingsUpdatePayload
): Promise<CompanySettings> {
  return apiRequest<CompanySettings>("/api/v1/settings/company", {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}
