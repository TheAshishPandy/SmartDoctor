"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

export type AuthUser = {
  id: string;
  email: string;
  display_name: string;
  role: "patient" | "doctor" | "admin" | "receptionist" | "super_admin";
  is_verified: boolean;
};

type AuthContextValue = {
  user: AuthUser | null;
  loading: boolean;
  refreshUser: () => Promise<AuthUser | null>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      const response = await fetch("/api/auth/me", { cache: "no-store" });
      if (!response.ok) {
        setUser(null);
        if (response.status === 401 && !["/login", "/login/patient", "/login/doctor", "/login/receptionist", "/login/admin", "/register", "/forgot-password"].includes(pathname)) {
          let lastRole = "patient";
          try {
            const savedRole = window.sessionStorage.getItem("smartdoctor_last_role");
            if (savedRole === "super_admin") lastRole = "admin";
            else if (savedRole === "doctor" || savedRole === "receptionist" || savedRole === "patient" || savedRole === "admin") lastRole = savedRole;
          } catch {}
          router.replace(`/login/${lastRole}`);
        }
        return null;
      }
      const data = (await response.json()) as AuthUser;
      setUser(data);
      try { window.sessionStorage.setItem("smartdoctor_last_role", data.role); } catch {}
      return data;
    } catch {
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, [pathname, router]);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    const checkSession = () => {
      if (document.visibilityState === "visible") void refreshUser();
    };
    const interval = window.setInterval(() => void refreshUser(), 60_000);
    window.addEventListener("focus", checkSession);
    document.addEventListener("visibilitychange", checkSession);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", checkSession);
      document.removeEventListener("visibilitychange", checkSession);
    };
  }, [refreshUser]);

  useEffect(() => {
    if (!loading && user && ["/login", "/login/patient", "/login/doctor", "/login/receptionist", "/login/admin"].includes(pathname)) {
      router.replace("/portal");
    }
  }, [loading, user, pathname, router]);

  const signOut = useCallback(async () => {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      setUser(null);
      window.location.assign("/login");
    }
  }, []);

  const isPublicPath = ["/login", "/login/patient", "/login/doctor", "/login/receptionist", "/login/admin", "/register", "/forgot-password"].includes(pathname);

  return (
    <AuthContext.Provider value={{ user, loading, refreshUser, signOut }}>
      {!isPublicPath && (loading || !user) ? null : children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}
