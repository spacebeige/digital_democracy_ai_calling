import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import type { Role } from '../types/api';

interface ProtectedRouteProps {
  children: React.ReactNode;
  roles?: Role[];
}

export function ProtectedRoute({ children, roles }: ProtectedRouteProps) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-400 text-sm">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (roles && !roles.includes(user.role)) {
    return (
      <div className="p-8">
        <div className="max-w-lg rounded border border-red-900/60 bg-red-950/30 p-5 text-red-200">
          <h2 className="text-sm font-semibold uppercase tracking-wider">Access Denied (403)</h2>
          <p className="mt-2 text-xs text-red-300">
            Role <span className="font-mono font-semibold">{user.role}</span> is not authorized to view this module.
          </p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
