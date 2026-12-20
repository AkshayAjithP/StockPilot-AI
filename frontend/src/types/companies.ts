export interface ManagedCompany {
  id: string;
  code: string;
  name: string;
  slug: string;
  email: string | null;
  phone: string | null;
  website: string | null;
  tax_id: string | null;
  address: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  country: string | null;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CompanyPayload {
  code: string;
  name: string;
  is_active: boolean;
  email?: string | null;
  phone?: string | null;
  website?: string | null;
  tax_id?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  country?: string | null;
  description?: string | null;
}

export interface CompanyFilters {
  search?: string;
  is_active?: "all" | "active" | "inactive";
}
