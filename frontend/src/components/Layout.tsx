import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  FileText,
  LogOut,
  Megaphone,
  Menu,
  MessageSquare,
  PhoneCall,
  Shield,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import type { Role } from '../types/api';

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  roles: Role[];
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Overview', icon: Activity, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/voice', label: 'Voice Operations', icon: PhoneCall, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/sms', label: 'SMS Operations', icon: MessageSquare, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/grievances', label: 'Grievances', icon: FileText, roles: ['ADMIN', 'OPERATOR', 'ANALYST', 'CITIZEN'] },
  { to: '/contacts', label: 'Contacts & Consent', icon: Users, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/campaigns', label: 'Campaigns', icon: Megaphone, roles: ['ADMIN', 'OPERATOR'] },
  { to: '/analytics', label: 'Analytics', icon: BarChart3, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/admin', label: 'Administration', icon: Shield, roles: ['ADMIN'] },
];

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  const visibleNav = NAV_ITEMS.filter((item) => user && item.roles.includes(user.role));

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 w-60 bg-slate-900 border-r border-slate-800 flex flex-col transition-transform md:static md:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-14 px-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <div className="text-xs font-bold tracking-widest uppercase text-sky-400">Digital Democracy</div>
            <div className="text-[11px] text-slate-400">Civic Ops Console · v5.1</div>
          </div>
          <button
            className="md:hidden text-slate-400 hover:text-slate-200"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 px-2 py-3 space-y-1 overflow-y-auto">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active = location.pathname === item.to;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 px-3 py-2 rounded text-xs font-medium transition-colors ${
                  active
                    ? 'bg-slate-800 text-sky-300 border-l-2 border-sky-400'
                    : 'text-slate-300 hover:bg-slate-800/60 hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 bg-slate-900/90">
          <div className="flex items-center justify-between">
            <div className="min-w-0">
              <div className="text-xs font-medium text-slate-200 truncate">{user?.username}</div>
              <div className="text-[10px] font-mono uppercase tracking-wider text-amber-400">
                {user?.role}
              </div>
            </div>
            <button
              onClick={logout}
              className="p-1.5 rounded text-slate-400 hover:text-red-300 hover:bg-slate-800"
              title="Sign out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 bg-slate-900/70 border-b border-slate-800 px-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              className="md:hidden text-slate-300 hover:text-white"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="text-xs font-mono text-slate-400 uppercase tracking-wider">
              {visibleNav.find((n) => n.to === location.pathname)?.label || 'Console'}
            </span>
          </div>
          <div className="text-[11px] font-mono text-slate-400">
            JWT Session Active · RBAC Enforced
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
