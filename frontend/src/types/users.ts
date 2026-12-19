export type UserRole = "superadmin" | "user";

export interface ManagedUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole | string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface CreateUserPayload {
  full_name: string;
  email: string;
  password: string;
  role: UserRole;
}

export interface UpdateUserStatusPayload {
  is_active: boolean;
}
