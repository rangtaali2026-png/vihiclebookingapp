'use client';

import React, { createContext, useContext, useState, useEffect } from 'react';

export type UserRole = 'SUPER_ADMIN' | 'PLANT_SUPERVISOR' | 'FLEET_ADMIN' | 'EMPLOYEE_RIDER' | 'DRIVER' | 'DISPATCHER' | 'FH_APPROVER' | 'UH_APPROVER' | 'FH_HR_ADMIN';

export interface UserSession {
  userId: string;
  fullName: string;
  email: string;
  role: UserRole;
  siteId: string | null;
  siteName: string;
  employeeId?: string;
  department?: string;
  mobile?: string;
  expiresAt?: number;
}

export function homeForRole(role: UserRole): string {
  if (role === 'EMPLOYEE_RIDER') return '/book';
  if (role === 'SUPER_ADMIN') return '/super-admin/sites';
  if (role === 'FH_APPROVER' || role === 'UH_APPROVER') return '/approvals';
  if (role === 'DRIVER') return '/driver';
  return '/dispatch';
}

export function clearCorporateSession() {
  localStorage.removeItem('plant_transit_active_session');
  localStorage.removeItem('user_profile');
  localStorage.removeItem('auth_token');
  document.cookie = 'app-user-role=; path=/; max-age=0;';
  document.cookie = 'app-auth-session=; path=/; max-age=0;';
}

interface AuthContextType {
  session: UserSession | null;
  isAuthenticated: boolean;
  login: (sessionData: UserSession, token: string) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType>({
  session: null, isAuthenticated: false, login: () => {}, logout: () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<UserSession | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    try {
      const saved = localStorage.getItem('plant_transit_active_session');
      const token = localStorage.getItem('auth_token');
      const restored = saved ? JSON.parse(saved) as UserSession : null;
      if (restored?.userId && token && restored.expiresAt && restored.expiresAt > Date.now() / 1000) {
        setSession(restored);
      } else {
        clearCorporateSession();
      }
    } catch {
      clearCorporateSession();
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!session?.expiresAt) return;
    const timer = window.setTimeout(() => {
      clearCorporateSession();
      setSession(null);
    }, Math.max(0, session.expiresAt * 1000 - Date.now()));
    return () => window.clearTimeout(timer);
  }, [session]);

  const login = (sessionData: UserSession, token: string) => {
    if (!token) throw new Error('No authenticated session returned.');
    localStorage.setItem('auth_token', token);
    localStorage.setItem('plant_transit_active_session', JSON.stringify(sessionData));
    // Compatibility with the existing approval, dispatch and reporting modules.
    localStorage.setItem('user_profile', JSON.stringify({
      ...sessionData, id: sessionData.userId, name: sessionData.fullName,
      full_name: sessionData.fullName, role: sessionData.role,
    }));
    setSession(sessionData);
  };

  const logout = () => {
    clearCorporateSession();
    setSession(null);
  };

  if (loading) return <div className="session-loader"><span className="loading-dot" /> Loading SmartDrive…</div>;
  return (
    <AuthContext.Provider value={{ session, isAuthenticated: !!session, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
