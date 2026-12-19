import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  api,
  getAuthToken,
  setAuthToken,
  setUnauthorizedHandler,
  type ApiAuthStatus,
  type ApiAuthUser,
} from "@/services/api";

interface AuthContextValue {
  authReady: boolean;
  authRequired: boolean;
  isAuthenticated: boolean;
  authStatus: ApiAuthStatus | null;
  user: ApiAuthUser | null;
  authError: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshAuth: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [authReady, setAuthReady] = useState(false);
  const [authStatus, setAuthStatus] = useState<ApiAuthStatus | null>(null);
  const [user, setUser] = useState<ApiAuthUser | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);

  const authRequired = authStatus?.auth_required ?? false;
  const isAuthenticated = authReady && (!authRequired || user !== null);

  const clearSession = useCallback(() => {
    setAuthToken(null);
    setUser(null);
  }, []);

  const refreshAuth = useCallback(async () => {
    setAuthError(null);
    try {
      const status = await api.authStatus();
      setAuthStatus(status);
      if (!status.auth_required) {
        setUser({ username: "local-dev", role: "admin", auth_method: "local_dev" });
        return;
      }
      const existing = getAuthToken();
      if (!existing) {
        setUser(null);
        return;
      }
      try {
        const me = await api.me();
        setUser({ username: me.username, role: me.role, auth_method: me.auth_method });
      } catch {
        clearSession();
      }
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to reach authentication service.");
      // Fail closed when auth status cannot be determined
      setAuthStatus({
        auth_required: true,
        auth_mode: "unconfigured",
        accounts_configured: false,
        token_auth_enabled: false,
        api_key_enabled: false,
      });
      setUser(null);
    } finally {
      setAuthReady(true);
    }
  }, [clearSession]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession();
    });
    void refreshAuth();
    return () => setUnauthorizedHandler(null);
  }, [clearSession, refreshAuth]);

  const login = useCallback(async (username: string, password: string) => {
    setAuthError(null);
    const res = await api.login(username, password);
    setAuthToken(res.access_token);
    setUser({ username: res.user.username, role: res.user.role, auth_method: "token" });
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Clear local session regardless of network failure
    } finally {
      clearSession();
    }
  }, [clearSession]);

  return (
    <AuthContext.Provider
      value={{
        authReady,
        authRequired,
        isAuthenticated,
        authStatus,
        user,
        authError,
        login,
        logout,
        refreshAuth,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
