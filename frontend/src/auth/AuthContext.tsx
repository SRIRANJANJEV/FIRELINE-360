import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { lastRefreshFailure, refreshAccessToken, setAccessToken, setSessionLostHandler } from '../api';
import * as Field from '../field/store';
import { identityService, Me } from '../api/services/identity.service';
import { clearApiCache } from '../components/ui';

interface AuthState {
  user: Me | null;
  loading: boolean;
  /** True when the server could not be reached at start-up (not the same as "signed out"). */
  serverUnreachable: boolean;
  /** True after a signed-in session ended on its own (expired or revoked), so the login screen can say why. */
  sessionExpired: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  /** UI convenience only; every permission is enforced again by the API. */
  can: (permission: string) => boolean;
}

const Ctx = createContext<AuthState | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [serverUnreachable, setServerUnreachable] = useState(false);
  const [sessionExpired, setSessionExpired] = useState(false);

  const reload = useCallback(async () => {
    try {
      const me = await identityService.me();
      setUser(me);
      // minimal profile for the offline field copy (no tokens, no permissions)
      Field.saveProfile({ id: me.id, display_name: me.display_name, role: me.role, organisation: me.organisation?.name ?? null });
    } catch { setUser(null); }
  }, []);

  useEffect(() => {
    // Called by the API client when a refresh fails after a 401: the session expired or was revoked.
    // The offline field queue is deliberately kept (it is cleared only on explicit sign-out).
    setSessionLostHandler(() => {
      setAccessToken(null);
      clearApiCache();
      setUser((u) => { if (u) setSessionExpired(true); return null; });
    });
    (async () => {
      // Restore a session from the httpOnly refresh cookie, if any.
      if (await refreshAccessToken()) await reload();
      else setServerUnreachable(lastRefreshFailure === 'network');
      setLoading(false);
    })();
    return () => setSessionLostHandler(null);
  }, [reload]);

  const login = useCallback(async (email: string, password: string) => {
    const r = await identityService.login(email, password);
    setAccessToken(r.access_token);
    setUser(r.user);
    setServerUnreachable(false);
    setSessionExpired(false);
    await reload();
  }, [reload]);

  const logout = useCallback(async () => {
    try { await identityService.logout(); } finally {
      setAccessToken(null); setUser(null); setSessionExpired(false); clearApiCache(); Field.clearAll();
    }
  }, []);

  const value = useMemo<AuthState>(() => ({
    user, loading, serverUnreachable, sessionExpired, login, logout, reload, can: (p: string) => !!user?.permissions.includes(p),
  }), [user, loading, serverUnreachable, sessionExpired, login, logout, reload]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

export function useAuth(): AuthState {
  const c = useContext(Ctx);
  if (!c) throw new Error('useAuth outside AuthProvider');
  return c;
}
