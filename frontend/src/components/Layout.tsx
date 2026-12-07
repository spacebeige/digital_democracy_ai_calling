import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  FileText,
  Globe,
  LogOut,
  Megaphone,
  Menu,
  MessageSquare,
  Moon,
  PhoneCall,
  Shield,
  Sun,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { useTheme } from '../theme/ThemeContext';
import type { Role } from '../types/api';

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  roles: Role[];
}

const NAV_ITEMS: NavItem[] = [
  { to: '/citizen', label: 'Citizen Portal', icon: Globe, roles: ['ADMIN', 'OPERATOR', 'DEPARTMENT_OFFICER', 'ANALYST', 'CITIZEN'] },
  { to: '/', label: 'Executive Overview', icon: Activity, roles: ['ADMIN', 'OPERATOR', 'DEPARTMENT_OFFICER', 'ANALYST'] },
  { to: '/voice', label: 'Live & Outbound Calls', icon: PhoneCall, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/sms', label: 'SMS Notifications', icon: MessageSquare, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/grievances', label: 'Tickets & Grievances', icon: FileText, roles: ['ADMIN', 'OPERATOR', 'DEPARTMENT_OFFICER', 'ANALYST', 'CITIZEN'] },
  { to: '/contacts', label: 'Citizens & Consent', icon: Users, roles: ['ADMIN', 'OPERATOR', 'ANALYST'] },
  { to: '/campaigns', label: 'Outreach Campaigns', icon: Megaphone, roles: ['ADMIN', 'OPERATOR'] },
  { to: '/analytics', label: 'Analytics & Reports', icon: BarChart3, roles: ['ADMIN', 'OPERATOR', 'DEPARTMENT_OFFICER', 'ANALYST'] },
  { to: '/admin', label: 'Administration', icon: Shield, roles: ['ADMIN'] },
];

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  const visibleNav = NAV_ITEMS.filter((item) => user && item.roles.includes(user.role));

  return (
    <div
      className="min-h-screen flex"
      style={{ backgroundColor: 'var(--bg)', color: 'var(--text-primary)' }}
    >
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 w-64 flex flex-col transition-transform md:static md:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
        style={{
          backgroundColor: 'var(--surface)',
          borderRight: '1px solid var(--border)',
        }}
      >
        <div
          className="h-16 px-5 flex items-center justify-between"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <div>
            <div className="font-editorial text-2xl leading-none tracking-tight" style={{ color: 'var(--text-primary)' }}>
              AWAAZ
            </div>
            <div className="text-[11px] font-medium mt-0.5" style={{ color: 'var(--text-secondary)' }}>
              Citizen Governance Platform
            </div>
          </div>
          <button
            className="md:hidden p-1.5 rounded-lg"
            style={{ color: 'var(--text-secondary)' }}
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active = location.pathname === item.to;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className="flex items-center gap-3 px-3.5 py-2.5 awaaz-control text-xs font-semibold transition-colors"
                style={
                  active
                    ? { backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }
                    : { color: 'var(--text-secondary)' }
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="p-4" style={{ borderTop: '1px solid var(--border)' }}>
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="text-xs font-semibold truncate">{user?.username}</div>
              <div
                className="inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider"
                style={{ backgroundColor: 'var(--accent)', color: 'var(--accent-fg)' }}
              >
                {user?.role}
              </div>
            </div>
            <button
              onClick={logout}
              className="p-2 awaaz-control transition-colors"
              style={{ backgroundColor: 'var(--secondary)', color: 'var(--secondary-fg)' }}
              title="Sign out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header
          className="h-16 px-5 md:px-6 flex items-center justify-between"
          style={{
            backgroundColor: 'var(--surface)',
            borderBottom: '1px solid var(--border)',
          }}
        >
          <div className="flex items-center gap-3">
            <button
              className="md:hidden p-1.5 rounded-lg"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
              {visibleNav.find((n) => n.to === location.pathname)?.label || 'AWAAZ Workspace'}
            </span>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden sm:inline text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              Multilingual AI · RBAC Protected
            </span>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle light or dark theme"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 awaaz-control text-xs font-semibold"
              style={{
                backgroundColor: 'var(--secondary)',
                color: 'var(--secondary-fg)',
                border: '1px solid var(--border)',
              }}
            >
              {theme === 'light' ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
              <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 md:p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
