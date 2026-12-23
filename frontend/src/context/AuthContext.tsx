import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, setUnauthorizedHandler } from "../api/client";
import type { UserResponse } from "../api/types";

const TOKEN_STORAGE_KEY = "researchpilot_access_token";

interface AuthContextValue {
  token: string | null;
  user: UserResponse | null;
  isLoading: boolean;
  sessionNotice: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName?: string) => Promise<void>;
  logout: (notice?: string) => void;
  clearNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY),
  );
  const [user, setUser] = useState<UserResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(token));
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const logout = useCallback((notice?: string) => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setUser(null);
    if (notice) {
      setSessionNotice(notice);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      logout("Your session expired or is no longer valid. Please sign in again.");
    });
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    let active = true;
    if (!token) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    api
      .me(token)
      .then((profile) => {
        if (active) {
          setUser(profile);
        }
      })
      .catch(() => {
        if (active) {
          logout("Your session expired. Please sign in again.");
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [token, logout]);

  const login = useCallback(async (email: string, password: string) => {
    setSessionNotice(null);
    const res = await api.login({ email, password });
    localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    const profile = await api.me(res.access_token);
    setToken(res.access_token);
    setUser(profile);
  }, []);

  const register = useCallback(
    async (email: string, password: string, fullName?: string) => {
      setSessionNotice(null);
      await api.register({
        email,
        password,
        ...(fullName?.trim() ? { full_name: fullName.trim() } : {}),
      });
      await login(email, password);
    },
    [login],
  );

  const clearNotice = useCallback(() => setSessionNotice(null), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      isLoading,
      sessionNotice,
      login,
      register,
      logout,
      clearNotice,
    }),
    [token, user, isLoading, sessionNotice, login, register, logout, clearNotice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
