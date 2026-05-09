"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setActiveOrgId, type Membership, type User } from "@/lib/api";

const ACTIVE_ORG_KEY = "dpdpscout.activeOrgId";

type AuthContextValue = {
  user: User | null;
  memberships: Membership[];
  activeOrgId: string | null;
  /**
   * The current user's role in the active org. Null when no active
   * membership (logged-out, or org-less user). RBAC-visible UI uses
   * this to decide which controls to render.
   */
  currentRole: "admin" | "member" | "viewer" | null;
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
    // Navigate to the new workspace's home rather than reloading the
    // current URL: if the user is on /connections/{id} belonging to org
    // A and switches to org B, reloading the same URL would 404 (and
    // then WrongWorkspace would offer to switch back to A — a loop).
    // /scans is the safe landing page in any workspace context.
    if (typeof window !== "undefined") window.location.href = "/scans";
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

  const currentRole =
    memberships.find((m) => m.org_id === activeOrgId)?.role ?? null;

  return (
    <AuthContext.Provider
      value={{
        user,
        memberships,
        activeOrgId,
        currentRole,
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
  currentRole: null,
  isLoading: false,
  isAuthenticated: false,
  setActiveOrg: () => {},
  refetch: async () => {},
  logout: async () => {},
};

export function useAuth(): AuthContextValue {
  return useContext(AuthContext) ?? NULL_AUTH;
}
