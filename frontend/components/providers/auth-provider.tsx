"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { refreshSession, registerSessionListener, setAccessToken } from "@/lib/api-client";
import { authService, type RegisterInput } from "@/services/auth";
import type { User } from "@/types/api";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: Status;
  user: User | null;
  login: (email: string, password: string) => Promise<User>;
  register: (data: RegisterInput) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUserState] = useState<User | null>(null);
  const queryClient = useQueryClient();

  useEffect(() => {
    registerSessionListener((t) => {
      if (t) {
        setUserState(t.user);
        setStatus("authenticated");
      } else {
        setUserState(null);
        setStatus("anonymous");
      }
    });
    // Restore the session from the HttpOnly refresh cookie on first load.
    void refreshSession();
    return () => registerSessionListener(null);
  }, []);

  // Refresh shortly before the access token expires so idle tabs stay signed in.
  useEffect(() => {
    if (status !== "authenticated") return;
    const id = window.setInterval(() => void refreshSession(), 12 * 60 * 1000);
    return () => window.clearInterval(id);
  }, [status]);

  const login = useCallback(async (email: string, password: string) => {
    const t = await authService.login(email, password);
    setAccessToken(t.access_token);
    setUserState(t.user);
    setStatus("authenticated");
    return t.user;
  }, []);

  const register = useCallback(async (data: RegisterInput) => {
    await authService.register(data);
    await login(data.email, data.password);
  }, [login]);

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      setAccessToken(null);
      setUserState(null);
      setStatus("anonymous");
      queryClient.clear();
    }
  }, [queryClient]);

  const value = useMemo(
    () => ({ status, user, login, register, logout, setUser: setUserState }),
    [status, user, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
