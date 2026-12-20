export interface Category {
  id: string;
  company_id?: string;
  name: string;
  code: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CategoryPayload {
  company_id?: string;
  name: string;
  code: string;
  description?: string | null;
}
