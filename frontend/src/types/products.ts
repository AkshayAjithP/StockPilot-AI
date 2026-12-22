export interface ProductCategorySummary {
  id: string;
  name: string;
  code: string;
  is_active: boolean;
}

export interface Product {
  id: string;
  company_id?: string;
  name: string;
  sku: string;
  category_id: string;
  category: ProductCategorySummary;
  description: string | null;
  unit_of_measure: string;
  barcode: string | null;
  is_active: boolean;
  has_image?: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProductPayload {
  company_id?: string;
  name: string;
  sku: string;
  category_id: string;
  description?: string | null;
  unit_of_measure: string;
  barcode?: string | null;
}

export interface ProductFilters {
  search?: string;
  category_id?: string;
  company_id?: string;
  is_active?: "all" | "active" | "inactive";
}
