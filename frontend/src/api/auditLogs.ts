import { apiRequest } from "./client";

export interface AuditEventItem {
  id: string;
  event_id: string;
  occurred_at: string;
  actor_user_id: string | null;
  actor_email_snapshot: string | null;
  actor_role_snapshot: string | null;
  company_id: string | null;
  company_name_snapshot: string | null;
  warehouse_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  entity_label: string | null;
  outcome: string;
  request_id: string | null;
  source: string;
  metadata_json: Record<string, unknown>;
  changes_json: Record<string, unknown>;
}

export interface PaginatedAuditEvents {
  items: AuditEventItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AuditLogFilters {
  search?: string;
  action?: string;
  entity_type?: string;
  outcome?: string;
  company_id?: string;
  warehouse_id?: string;
  start_date?: string;
  end_date?: string;
  page?: number;
  page_size?: number;
}

export function fetchAuditLogs(filters: AuditLogFilters = {}): Promise<PaginatedAuditEvents> {
  const params = new URLSearchParams();
  if (filters.search) params.set("search", filters.search);
  if (filters.action) params.set("action", filters.action);
  if (filters.entity_type) params.set("entity_type", filters.entity_type);
  if (filters.outcome) params.set("outcome", filters.outcome);
  if (filters.company_id) params.set("company_id", filters.company_id);
  if (filters.warehouse_id) params.set("warehouse_id", filters.warehouse_id);
  if (filters.start_date) params.set("start_date", filters.start_date);
  if (filters.end_date) params.set("end_date", filters.end_date);
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));

  const query = params.toString();
  return apiRequest<PaginatedAuditEvents>(`/api/v1/audit-logs${query ? `?${query}` : ""}`);
}

export function fetchAuditLogDetail(auditId: string): Promise<AuditEventItem> {
  return apiRequest<AuditEventItem>(`/api/v1/audit-logs/${auditId}`);
}
