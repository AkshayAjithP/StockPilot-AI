export interface DefaultWarehouseSummary {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export interface ActiveSecurityPolicy {
  password_hashing: string;
  csrf_protection_enabled: boolean;
  session_ttl_hours: number;
  remember_me_ttl_days: number;
  login_max_failed_attempts: number;
  login_account_lockout_minutes: number;
  login_ip_max_failed_attempts: number;
  login_ip_window_minutes: number;
}

export interface CompanySettings {
  company_id: string;
  company_code: string;
  company_name: string;
  base_currency: string;
  timezone: string;
  fiscal_year_start_month: number;
  default_warehouse_id: string | null;
  default_warehouse: DefaultWarehouseSummary | null;
  negative_stock_policy: string;
  purchase_order_prefix: string;
  sales_order_prefix: string;
  stock_transfer_prefix: string;
  costing_available: boolean;
  costing_note: string;
  security_policy: ActiveSecurityPolicy;
  created_at: string | null;
  updated_at: string | null;
}

export interface CompanySettingsUpdatePayload {
  company_id?: string;
  base_currency: string;
  timezone: string;
  fiscal_year_start_month: number;
  default_warehouse_id: string | null;
  negative_stock_policy: string;
  purchase_order_prefix: string;
  sales_order_prefix: string;
  stock_transfer_prefix: string;
}
