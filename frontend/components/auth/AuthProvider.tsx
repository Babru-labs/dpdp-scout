"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setActiveOrgId, type Membership, type User } from "@/lib/api";

const ACTIVE_ORG_KEY = "dpdpscout.activeOrgId";

type AuthContextValue = {
  user: User | null;
  memberships: Membership[];
  activeOrgId: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  setActiveOrg: (orgId: string) => void;
  refetch: () => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [activeOrgId, setActiveOrgIdState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const refetch = useCallback(async () => {
    try {
      const me = await api.auth.me();
      setUser(me);
      const mems = await api.auth.memberships();
      setMemberships(mems);

      // Resolve active org. Order:
      //  1. localStorage value, if it's still a valid membership
      //  2. first membership
      //  3. null (will be empty for users with no memberships)
      const stored = typeof window !== "undefined"
        ? window.localStorage.getItem(ACTIVE_ORG_KEY)
        : null;
      const validStored = mems.find((m) => m.org_id === stored)?.org_id;
      const next = validStored ?? mems[0]?.org_id ?? null;
      setActiveOrgIdState(next);
      setActiveOrgId(next); // sync the api.ts singleton so X-Org-Id is sent
    } catch {
      setUser(null);
      setMemberships([]);
      setActiveOrgIdState(null);
      setActiveOrgId(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const setActiveOrg = useCallback((orgId: string) => {
    setActiveOrgIdState(orgId);
    setActiveOrgId(orgId);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(ACTIVE_ORG_KEY, orgId);
    }
    // Force a hard refresh so React Query and any in-flight requests see the
    // new org. Cheap UX cost for the rare multi-org switch.
    if (typeof window !== "undefined") window.location.reload();
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.auth.logout();
    } catch {
      // proceed with local clear even if server returned error
    }
    setUser(null);
    setMemberships([]);
    setActiveOrgIdState(null);
    setActiveOrgId(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(ACTIVE_ORG_KEY);
    }
  }, []);

  useEffect(() => {
    refetch();
  }, [refetch]);

  // Sync Sentry user context. setUser({}) clears it. Wrapped in
  // dynamic import so SSR / build-time evaluation doesn't load the
  // SDK; runtime client-only.
  useEffect(() => {
    if (typeof window === "undefined") return;
    import("@sentry/nextjs").then((Sentry) => {
      if (user) {
        Sentry.setUser({ id: user.id, email: user.email });
      } else {
        Sentry.setUser(null);
      }
    }).catch(() => {
      // SDK might not be initialized (dev without DSN); ignore.
    });
  }, [user]);

  return (
    <AuthContext.Provider
      value={{
        user,
        memberships,
        activeOrgId,
        isLoading,
        isAuthenticated: user !== null,
        setActiveOrg,
        refetch,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// Safe defaults — when used outside AuthProvider (e.g., in unit tests that
// mount layout components in isolation), we return a logged-out shape
// rather than throwing. RequireAuth still gates real protected pages, so
// the production path always has the real provider in scope.
const NULL_AUTH: AuthContextValue = {
  user: null,
  memberships: [],
  activeOrgId: null,
  isLoading: false,
  isAuthenticated: false,
  setActiveOrg: () => {},
  refetch: async () => {},
  logout: async () => {},
};

export function useAuth(): AuthContextValue {
  return useContext(AuthContext) ?? NULL_AUTH;
}
