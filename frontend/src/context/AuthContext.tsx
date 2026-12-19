import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { fetchCurrentUser, loginRequest, logoutRequest } from "../api/auth";
import { ApiError, setCsrfToken } from "../api/client";
import type { LoginPayload, User } from "../types/auth";

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isInitializing: boolean;
  login: (payload: LoginPayload) => Promise<void>;
  logout: () => Promise<void>;
  setAuthenticatedUser: (user: User, csrfToken?: string) => void;
  clearSession: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);

  useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then((data) => {
        if (!active) return;
        setCsrfToken(data.csrf_token);
        setUser(data.user);
      })
      .catch((error: unknown) => {
        if (!active) return;
        setCsrfToken(null);
        setUser(null);
        if (error instanceof ApiError && error.status !== 401) {
          // Leave user unauthenticated; login screen will display server errors on submit.
          console.error("Session check failed:", error.message);
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (payload: LoginPayload) => {
    const data = await loginRequest(payload);
    setCsrfToken(data.csrf_token);
    setUser(data.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutRequest();
    } finally {
      setCsrfToken(null);
      setUser(null);
    }
  }, []);

  const setAuthenticatedUser = useCallback((nextUser: User, csrfToken?: string) => {
    if (csrfToken) {
      setCsrfToken(csrfToken);
    }
    setUser(nextUser);
  }, []);

  const clearSession = useCallback(() => {
    setCsrfToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: user !== null,
      isInitializing,
      login,
      logout,
      setAuthenticatedUser,
      clearSession,
    }),
    [user, isInitializing, login, logout, setAuthenticatedUser, clearSession]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
