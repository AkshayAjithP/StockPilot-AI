export interface Warehouse {
  id: string;
  name: string;
  code: string;
  address: string | null;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface WarehousePayload {
  name: string;
  code: string;
  address?: string | null;
  description?: string | null;
}
