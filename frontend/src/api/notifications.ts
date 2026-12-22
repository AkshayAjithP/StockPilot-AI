import { apiRequest } from "./client";
import type { PaginatedResult } from "../types/pagination";

export interface NotificationItem {
  id: string;
  company_id: string;
  warehouse_id: string | null;
  user_id: string | null;
  event_type: string;
  severity: "INFO" | "WARNING" | "CRITICAL";
  title: string;
  message: string;
  entity_type: string | null;
  entity_id: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export function fetchUnreadNotificationCount(params?: {
  company_id?: string;
  warehouse_id?: string;
}): Promise<{ unread_count: number }> {
  const sp = new URLSearchParams();
  if (params?.company_id) sp.set("company_id", params.company_id);
  if (params?.warehouse_id) sp.set("warehouse_id", params.warehouse_id);
  const q = sp.toString();
  return apiRequest<{ unread_count: number }>(`/api/v1/notifications/unread-count${q ? `?${q}` : ""}`);
}

export function fetchNotifications(params?: {
  company_id?: string;
  warehouse_id?: string;
  unread_only?: boolean;
  page?: number;
  page_size?: number;
}): Promise<PaginatedResult<NotificationItem>> {
  const sp = new URLSearchParams();
  if (params?.company_id) sp.set("company_id", params.company_id);
  if (params?.warehouse_id) sp.set("warehouse_id", params.warehouse_id);
  if (params?.unread_only) sp.set("unread_only", "true");
  if (params?.page) sp.set("page", String(params.page));
  if (params?.page_size) sp.set("page_size", String(params.page_size));
  const q = sp.toString();
  return apiRequest<PaginatedResult<NotificationItem>>(`/api/v1/notifications${q ? `?${q}` : ""}`);
}

export function markNotificationRead(id: string): Promise<NotificationItem> {
  return apiRequest<NotificationItem>(`/api/v1/notifications/${id}/read`, {
    method: "PATCH",
    includeCsrf: true,
  });
}

export function markAllNotificationsRead(params?: {
  company_id?: string;
  warehouse_id?: string;
}): Promise<{ updated_count: number }> {
  const sp = new URLSearchParams();
  if (params?.company_id) sp.set("company_id", params.company_id);
  if (params?.warehouse_id) sp.set("warehouse_id", params.warehouse_id);
  const q = sp.toString();
  return apiRequest<{ updated_count: number }>(`/api/v1/notifications/mark-all-read${q ? `?${q}` : ""}`, {
    method: "POST",
    includeCsrf: true,
  });
}
