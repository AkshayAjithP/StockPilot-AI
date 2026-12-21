export interface Customer {
  id: string;
  company_id: string;
  code: string;
  name: string;
  contact_person: string | null;
  email: string | null;
  phone: string | null;
  billing_address: string | null;
  shipping_address: string | null;
  tax_id: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomerPayload {
  company_id?: string | null;
  code: string;
  name: string;
  contact_person?: string | null;
  email?: string | null;
  phone?: string | null;
  billing_address?: string | null;
  shipping_address?: string | null;
  tax_id?: string | null;
  notes?: string | null;
  is_active?: boolean;
}

export interface CustomerFilters {
  company_id?: string;
  search?: string;
  is_active?: boolean;
}
