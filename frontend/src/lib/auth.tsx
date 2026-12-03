import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { ApiError, api, call, type Me } from "../api/client";
import { clearTourPostponed } from "../tour/postpone";
import { hasAny } from "./nav";

interface AuthValue {
  me: Me | null;
  loading: boolean;
  /** True if the user has ANY of the permissions. */
  can: (...anyOf: string[]) => boolean;
  refresh: () => Promise<unknown>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await call(api.GET("/api/auth/me"));
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    retry: false,
    staleTime: 60_000,
  });
  const logout = useCallback(async () => {
    clearSessionExpired();
    clearTourPostponed(); // "Más tarde" lasts until the next login
    try {
      await call(api.POST("/api/auth/logout"));
    } finally {
      // First mark the user as logged out (the protected screens unmount and redirect), then
      // drop every other cached answer. Clearing "me" itself would re-create it as pending and
      // refetch while the screens are still mounted.
      await qc.cancelQueries();
      qc.setQueryData(["me"], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    }
  }, [qc]);
  const value = useMemo<AuthValue>(
    () => ({
      me: me.data ?? null,
      loading: me.isPending,
      can: (...anyOf) => hasAny(me.data?.permissions ?? [], anyOf),
      refresh: () => me.refetch(),
      logout,
    }),
    [me, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

/** Renders children only with one of the permissions (the API enforces it anyway). */
export function Can({ anyOf, children }: { anyOf: string[]; children: ReactNode }) {
  const { can } = useAuth();
  return can(...anyOf) ? <>{children}</> : null;
}

/** Set when a request answers 401 while the user had a session; the login screen shows
 * "Tu sesión venció" once. Kept outside the navigation state: several redirects to the login
 * screen can race (the route guard also redirects), and the last one would drop that state. */
let expiredFlag = false;
export function markSessionExpired() {
  expiredFlag = true;
}
export function sessionExpired(): boolean {
  return expiredFlag;
}
export function clearSessionExpired() {
  expiredFlag = false;
}
