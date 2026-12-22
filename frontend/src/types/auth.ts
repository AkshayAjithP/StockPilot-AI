export interface Company {
  id: string;
  name: string;
  slug: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  last_login_at: string | null;
  company: Company | null;
  assigned_warehouse_ids?: string[];
}

export interface AuthResponse {
  user: User;
  csrf_token: string;
}

export interface LoginPayload {
  email: string;
  password: string;
  remember_me: boolean;
}

export interface UpdateUsernamePayload {
  email: string;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
  confirm_password: string;
}

export interface ActiveSession {
  id: string;
  is_current: boolean;
  created_at: string;
  last_activity_at: string | null;
  expires_at: string;
  remember_me: boolean;
  browser: string;
  platform: string;
  device_description: string;
  ip_address: string | null;
}

export interface ActiveSessionsListResponse {
  sessions: ActiveSession[];
  total: number;
}

export interface RevokeSessionResponse {
  message: string;
  revoked_current: boolean;
}

export interface RevokeOtherSessionsResponse {
  message: string;
  revoked_count: number;
}
