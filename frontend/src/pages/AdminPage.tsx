import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Shield, UserPlus } from 'lucide-react';
import { apiClient } from '../api/client';
import type { AuditLogItem, PaginatedResponse, Role, UserRecord } from '../types/api';

export function AdminPage() {
  const qc = useQueryClient();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Role>('OPERATOR');
  const [userErr, setUserErr] = useState<string | null>(null);

  const users = useQuery<PaginatedResponse<UserRecord>>({
    queryKey: ['admin-users'],
    queryFn: async () => (await apiClient.get<PaginatedResponse<UserRecord>>('/auth/users?skip=0&limit=50')).data,
  });

  const auditLogs = useQuery<PaginatedResponse<AuditLogItem>>({
    queryKey: ['admin-audit-logs'],
    queryFn: async () =>
      (await apiClient.get<PaginatedResponse<AuditLogItem>>('/api/v1/ops/audit-logs?skip=0&limit=50')).data,
  });

  const health = useQuery({
    queryKey: ['system-health'],
    queryFn: async () => (await apiClient.get('/health')).data,
  });

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setUserErr(null);
    try {
      await apiClient.post('/auth/users', { username, password, role });
      setUsername('');
      setPassword('');
      qc.invalidateQueries({ queryKey: ['admin-users'] });
      qc.invalidateQueries({ queryKey: ['admin-audit-logs'] });
    } catch (err) {
      setUserErr(err instanceof Error ? err.message : 'Failed to create user');
    }
  };

  const toggleActive = async (u: UserRecord) => {
    try {
      await apiClient.patch(`/auth/users/${u.id}`, { is_active: !u.is_active });
      qc.invalidateQueries({ queryKey: ['admin-users'] });
      qc.invalidateQueries({ queryKey: ['admin-audit-logs'] });
    } catch (err) {
      setUserErr(err instanceof Error ? err.message : 'Failed to update user');
    }
  };

  return (
    <div className="space-y-6">
      {/* Create User */}
      <div className="rounded border border-slate-800 bg-slate-900 p-4">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
          <UserPlus className="w-4 h-4 text-sky-400" />
          Create Operator / Analyst / Citizen User
        </h2>
        <form onSubmit={handleCreateUser} className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <input
            type="text"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="username"
            className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
          <input
            type="password"
            required
            minLength={6}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="password (min 6 chars)"
            className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
            className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          >
            <option value="ADMIN">ADMIN</option>
            <option value="OPERATOR">OPERATOR</option>
            <option value="ANALYST">ANALYST</option>
            <option value="CITIZEN">CITIZEN</option>
          </select>
          <button type="submit" className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-2 font-semibold text-white">
            Create User
          </button>
        </form>
        {userErr && <div className="mt-2 text-xs text-red-300">{userErr}</div>}
      </div>

      {/* Users + Config Readiness */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded border border-slate-800 bg-slate-900 overflow-hidden">
          <div className="p-3 border-b border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2">
            <Shield className="w-4 h-4 text-sky-400" />
            Users ({users.data?.total ?? 0})
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-3 py-2">Username</th>
                  <th className="px-3 py-2">Role</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {(users.data?.items || []).map((u) => (
                  <tr key={u.id}>
                    <td className="px-3 py-2 font-mono text-slate-200">{u.username}</td>
                    <td className="px-3 py-2 font-mono text-amber-300">{u.role}</td>
                    <td className="px-3 py-2 font-mono">
                      <span className={u.is_active ? 'text-emerald-400' : 'text-red-400'}>
                        {u.is_active ? 'ACTIVE' : 'DISABLED'}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <button
                        onClick={() => toggleActive(u)}
                        className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-800"
                      >
                        {u.is_active ? 'Disable' : 'Enable'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider text-slate-200">System Readiness (No Secrets)</h3>
          <pre className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] font-mono text-slate-300 overflow-x-auto">
            {JSON.stringify(health.data || {}, null, 2)}
          </pre>
        </div>
      </div>

      {/* Audit Logs */}
      <div className="rounded border border-slate-800 bg-slate-900 overflow-hidden">
        <div className="p-3 border-b border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-200">
          Security &amp; Operations Audit Log ({auditLogs.data?.total ?? 0})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2">Timestamp</th>
                <th className="px-3 py-2">Actor (Role)</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Resource</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {(auditLogs.data?.items || []).length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                    No audit events recorded yet.
                  </td>
                </tr>
              ) : (
                auditLogs.data?.items.map((a) => (
                  <tr key={a.id}>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-400">{a.created_at}</td>
                    <td className="px-3 py-2 font-mono text-slate-200">
                      {a.actor || 'anonymous'} {a.role ? `(${a.role})` : ''}
                    </td>
                    <td className="px-3 py-2 font-mono text-sky-300">{a.action}</td>
                    <td className="px-3 py-2 font-mono text-slate-300">{a.resource}</td>
                    <td className="px-3 py-2 font-mono text-slate-300">{a.status_code ?? '-'}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
