export interface Supplier {
  id: string;
  company_id?: string;
  code: string;
  name: string;
  contact_person: string | null;
  email: string | null;
  phone: string | null;
  alternate_phone: string | null;
  address: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  country: string | null;
  tax_id: string | null;
  website: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface SupplierPayload {
  company_id?: string;
  code: string;
  name: string;
  contact_person?: string | null;
  email?: string | null;
  phone?: string | null;
  alternate_phone?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  country?: string | null;
  tax_id?: string | null;
  website?: string | null;
  notes?: string | null;
  is_active: boolean;
}

export interface SupplierFilters {
  search?: string;
  company_id?: string;
  is_active?: "all" | "active" | "inactive";
}
