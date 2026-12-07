import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  apiClient,
  getAuthToken,
  registerUnauthorizedHandler,
  SESSION_EXPIRED_KEY,
  setAuthToken,
} from '../api/client';
import type { AuthUser, LoginResponse, Role } from '../types/api';

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const logout = useCallback(() => {
    sessionStorage.removeItem(SESSION_EXPIRED_KEY);
    setAuthToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(logout);
    const token = getAuthToken();
    if (!token) {
      setLoading(false);
      return;
    }
    apiClient
      .get<AuthUser>('/auth/me')
      .then((res) => setUser(res.data))
      .catch(() => {
        setAuthToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, [logout]);

  const login = useCallback(async (username: string, password: string) => {
    const res = await apiClient.post<LoginResponse>('/auth/login', {
      username: username.trim(),
      password,
    });
    const token = res.data?.access_token;
    if (!token || token.split('.').length !== 3) {
      setAuthToken(null);
      setUser(null);
      throw new Error('Authentication failed: invalid token returned by server.');
    }
    setAuthToken(token);
    try {
      const me = await apiClient.get<AuthUser>('/auth/me');
      if (!me.data?.username || !me.data?.role) {
        throw new Error('Authentication failed: user identity could not be verified.');
      }
      sessionStorage.removeItem(SESSION_EXPIRED_KEY);
      setUser(me.data);
    } catch (err) {
      setAuthToken(null);
      setUser(null);
      throw err;
    }
  }, []);

  const hasRole = useCallback(
    (...roles: Role[]) => {
      if (!user) return false;
      return roles.includes(user.role);
    },
    [user]
  );

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
