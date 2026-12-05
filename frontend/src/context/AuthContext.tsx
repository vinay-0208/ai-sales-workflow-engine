import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, configureApiAuth } from "../api/client";
import type { AuthUser, UserRole } from "../types/api";

const STORAGE_KEY = "salesops_jwt_token";

interface AuthContextValue {
  token: string | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  isManager: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function decodeJwtPayload(token: string): AuthUser | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
    const json = new TextDecoder().decode(bytes);
    const payload = JSON.parse(json) as {
      sub?: string;
      email?: string;
      role?: UserRole;
      exp?: number;
    };
    if (!payload.sub || !payload.email || !payload.role || !payload.exp) {
      return null;
    }
    if (payload.exp * 1000 <= Date.now()) {
      return null;
    }
    return {
      id: payload.sub,
      email: payload.email,
      role: payload.role,
      exp: payload.exp,
    };
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (!saved) return null;
    const decoded = decodeJwtPayload(saved);
    if (!decoded) {
      localStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return saved;
  });

  const user = useMemo(() => (token ? decodeJwtPayload(token) : null), [token]);

  const logout = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY);
    setToken(null);
  }, []);

  useEffect(() => {
    configureApiAuth(
      () => localStorage.getItem(STORAGE_KEY),
      () => {
        localStorage.removeItem(STORAGE_KEY);
        setToken(null);
      }
    );
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login(email, password);
    const decoded = decodeJwtPayload(res.access_token);
    if (!decoded) {
      throw new Error("Received invalid JWT token from server");
    }
    localStorage.setItem(STORAGE_KEY, res.access_token);
    setToken(res.access_token);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      isAuthenticated: Boolean(token && user),
      isManager: user?.role === "sales_manager",
      login,
      logout,
    }),
    [token, user, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
