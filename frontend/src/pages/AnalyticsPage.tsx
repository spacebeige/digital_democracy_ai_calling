import { useQuery } from '@tanstack/react-query';
import { BarChart3 } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiClient } from '../api/client';
import type { OpsOverview } from '../types/api';

export function AnalyticsPage() {
  const { data, isLoading, error } = useQuery<OpsOverview>({
    queryKey: ['ops-overview'],
    queryFn: async () => (await apiClient.get<OpsOverview>('/api/v1/ops/overview')).data,
  });

  if (isLoading) return <div className="text-xs font-mono text-slate-400">Loading analytics...</div>;
  if (error || !data) {
    return (
      <div className="rounded border border-red-900/60 bg-red-950/30 p-4 text-xs text-red-200">
        Failed to load analytics: {error instanceof Error ? error.message : 'Unknown error'}
      </div>
    );
  }

  const deptData = Object.entries(data.breakdowns.by_department).map(([name, count]) => ({ name, count }));
  const langData = Object.entries(data.breakdowns.by_language).map(([name, count]) => ({ name, count }));
  const smsData = Object.entries(data.sms.by_status).map(([name, count]) => ({ name, count }));

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-sky-400" />
          Live Backend Analytics (`/api/v1/ops/overview`)
        </h2>
        <span className="text-[11px] font-mono text-slate-400">
          Note: Historical call duration &amp; carrier latency series are not persisted in SQLite/Postgres yet.
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h3 className="text-xs font-mono uppercase text-slate-300 mb-3">Grievances by Department</h3>
          {deptData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-slate-500">No department data yet.</div>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={deptData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                  <Bar dataKey="count" fill="#38bdf8" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h3 className="text-xs font-mono uppercase text-slate-300 mb-3">Calls / Grievances by Language</h3>
          {langData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-slate-500">No language data yet.</div>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={langData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                  <Bar dataKey="count" fill="#34d399" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4 lg:col-span-2">
          <h3 className="text-xs font-mono uppercase text-slate-300 mb-3">SMS Volume by Delivery Status</h3>
          {smsData.length === 0 ? (
            <div className="h-48 flex items-center justify-center text-xs text-slate-500">No SMS volume yet.</div>
          ) : (
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={smsData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                  <Bar dataKey="count" fill="#fbbf24" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
