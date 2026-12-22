import { apiRequest } from "./client";

export interface SupplierProductItem {
  id: string;
  company_id: string;
  supplier: { id: string; code: string; name: string; is_active: boolean };
  product: { id: string; sku: string; name: string; unit_of_measure: string; is_active: boolean };
  supplier_sku: string | null;
  supplier_description: string | null;
  unit_price: string;
  currency: string;
  min_order_qty: string | null;
  lead_time_days: number | null;
  is_preferred: boolean;
  is_active: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedSupplierProducts {
  items: SupplierProductItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export function listSupplierProducts(filters: {
  supplier_id?: string;
  product_id?: string;
  is_preferred?: boolean;
  is_active?: boolean;
  search?: string;
  page?: number;
  page_size?: number;
} = {}): Promise<PaginatedSupplierProducts> {
  const params = new URLSearchParams();
  if (filters.supplier_id && filters.supplier_id !== "all") params.set("supplier_id", filters.supplier_id);
  if (filters.product_id && filters.product_id !== "all") params.set("product_id", filters.product_id);
  if (filters.is_preferred !== undefined) params.set("is_preferred", String(filters.is_preferred));
  if (filters.is_active !== undefined) params.set("is_active", String(filters.is_active));
  if (filters.search) params.set("search", filters.search);
  if (filters.page) params.set("page", String(filters.page));
  if (filters.page_size) params.set("page_size", String(filters.page_size));
  const query = params.toString();
  return apiRequest<PaginatedSupplierProducts>(`/api/v1/supplier-products${query ? `?${query}` : ""}`);
}

export function lookupSupplierProduct(
  supplierId: string,
  productId: string
): Promise<SupplierProductItem | null> {
  const params = new URLSearchParams({ supplier_id: supplierId, product_id: productId });
  return apiRequest<SupplierProductItem | null>(`/api/v1/supplier-products/lookup?${params.toString()}`);
}

export function createSupplierProduct(payload: {
  supplier_id: string;
  product_id: string;
  supplier_sku?: string;
  unit_price: string;
  currency?: string;
  min_order_qty?: string;
  lead_time_days?: number;
  is_preferred?: boolean;
  is_active?: boolean;
  notes?: string;
}): Promise<SupplierProductItem> {
  return apiRequest<SupplierProductItem>("/api/v1/supplier-products", {
    method: "POST",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function updateSupplierProduct(
  itemId: string,
  payload: {
    supplier_sku?: string | null;
    unit_price?: string;
    currency?: string;
    min_order_qty?: string | null;
    lead_time_days?: number | null;
    notes?: string | null;
  }
): Promise<SupplierProductItem> {
  return apiRequest<SupplierProductItem>(`/api/v1/supplier-products/${encodeURIComponent(itemId)}`, {
    method: "PUT",
    body: JSON.stringify(payload),
    includeCsrf: true,
  });
}

export function setPreferredSupplierProduct(itemId: string): Promise<SupplierProductItem> {
  return apiRequest<SupplierProductItem>(`/api/v1/supplier-products/${encodeURIComponent(itemId)}/preferred`, {
    method: "POST",
    includeCsrf: true,
  });
}

export function setSupplierProductStatus(itemId: string, isActive: boolean): Promise<SupplierProductItem> {
  return apiRequest<SupplierProductItem>(`/api/v1/supplier-products/${encodeURIComponent(itemId)}/status`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
    includeCsrf: true,
  });
}
