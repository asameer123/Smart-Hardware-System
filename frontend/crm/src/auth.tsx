import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Navigate } from 'react-router-dom';
import api, { clearSession, getStoredUser, isLoggedIn } from './lib/api';
import type { SessionUser } from './lib/api';

interface AuthState {
  user: SessionUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthState>({
  user: null, loading: true,
  login: async () => undefined, logout: async () => undefined, refreshUser: async () => undefined,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(() => (isLoggedIn() ? getStoredUser() : null));
  const [loading, setLoading] = useState<boolean>(isLoggedIn());

  const refreshUser = useCallback(async () => {
    if (!isLoggedIn()) { setUser(null); setLoading(false); return; }
    try {
      const me = await api.me();
      setUser(me as SessionUser);
    } catch {
      clearSession();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refreshUser(); }, [refreshUser]);

  const login = useCallback(async (email: string, password: string) => {
    await api.login(email.trim(), password);
    const me = await api.me();
    const u = me as SessionUser;
    if (!u.is_crm_staff) {
      clearSession();
      setUser(null);
      throw new Error('This account does not have CRM staff access. Please sign in with a staff account.');
    }
    setUser(u);
  }, []);

  const logout = useCallback(async () => {
    await api.logout();
    setUser(null);
  }, []);

  return <AuthContext.Provider value={{ user, loading, login, logout, refreshUser }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  return useContext(AuthContext);
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface">
        <div className="flex items-center gap-3 text-sm text-neutral-500">
          <span className="material-symbols-outlined animate-spin text-2xl text-brand">progress_activity</span>
          Loading your workspace…
        </div>
      </div>
    );
  }
  if (!user || !user.is_crm_staff) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export function hasRole(user: SessionUser | null, roles: string[]): boolean {
  if (!user) return false;
  // Mirror the backend: owners and superusers bypass CRM role restrictions.
  if (user.role === 'owner' || user.is_superuser) return true;
  return roles.includes(String(user.role ?? ''));
}

export function displayRoleLabel(user: SessionUser | null): string {
  if (user?.is_superuser && user.role !== 'owner') return 'Superuser';
  return user?.role === 'owner' ? 'Owner' : (user?.role ? String(user.role).replace(/_/g, ' ') : 'Staff');
}
