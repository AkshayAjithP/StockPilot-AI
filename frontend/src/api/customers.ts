import { apiRequest } from "./client";
import type { Customer, CustomerFilters, CustomerPayload } from "../types/customers";

export function listCustomersRequest(filters: CustomerFilters = {}): Promise<Customer[]> {
  const sp = new URLSearchParams();
  if (filters.company_id) sp.set("company_id", filters.company_id);
  if (filters.search) sp.set("search", filters.search);
  if (filters.is_active !== undefined) sp.set("is_active", String(filters.is_active));
  const q = sp.toString();
  return apiRequest<Customer[]>(`/api/v1/customers${q ? `?${q}` : ""}`);
}

export function createCustomerRequest(payload: CustomerPayload): Promise<Customer> {
  return apiRequest<Customer>("/api/v1/customers", {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function updateCustomerRequest(
  customerId: string,
  payload: Partial<CustomerPayload>
): Promise<Customer> {
  return apiRequest<Customer>(`/api/v1/customers/${customerId}`, {
    method: "PUT",
    includeCsrf: true,
    body: JSON.stringify(payload),
  });
}

export function updateCustomerStatusRequest(
  customerId: string,
  is_active: boolean
): Promise<Customer> {
  return apiRequest<Customer>(`/api/v1/customers/${customerId}/status`, {
    method: "PATCH",
    includeCsrf: true,
    body: JSON.stringify({ is_active }),
  });
}
