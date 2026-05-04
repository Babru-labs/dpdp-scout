"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, type User } from "@/lib/api";

type AuthContextValue = {
  user: User | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  refetch: () => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const refetch = useCallback(async () => {
    try {
      const me = await api.auth.me();
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.auth.logout();
    } catch {
      // proceed with local clear even if server returned error
    }
    setUser(null);
  }, []);

  useEffect(() => {
    refetch();
  }, [refetch]);

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: user !== null,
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
  isLoading: false,
  isAuthenticated: false,
  refetch: async () => {},
  logout: async () => {},
};

export function useAuth(): AuthContextValue {
  return useContext(AuthContext) ?? NULL_AUTH;
}
