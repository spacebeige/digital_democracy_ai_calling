import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, MessageSquare, PhoneCall, Radio } from 'lucide-react';
import { apiClient } from '../api/client';
import type { OpsOverview } from '../types/api';

function StatCard({
  label,
  value,
  sub,
  accent = 'text-slate-100',
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: string;
}) {
  return (
    <div className="rounded border border-slate-800 bg-slate-900 p-4">
      <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">{label}</div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${accent}`}>{value}</div>
      {sub && <div className="mt-1 text-[11px] text-slate-400">{sub}</div>}
    </div>
  );
}

export function DashboardPage() {
  const { data, isLoading, error } = useQuery<OpsOverview>({
    queryKey: ['ops-overview'],
    queryFn: async () => (await apiClient.get<OpsOverview>('/api/v1/ops/overview')).data,
    refetchInterval: 30000,
  });

  if (isLoading) {
    return <div className="text-xs text-slate-400 font-mono">Loading operational telemetry...</div>;
  }

  if (error || !data) {
    return (
      <div className="rounded border border-red-900/60 bg-red-950/30 p-4 text-xs text-red-200">
        Failed to load dashboard overview: {error instanceof Error ? error.message : 'Unknown error'}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="Total Grievances" value={data.grievances.total} sub={`${data.grievances.open} open`} />
        <StatCard
          label="Resolved Grievances"
          value={data.grievances.resolved}
          accent="text-emerald-400"
        />
        <StatCard
          label="Emergency Escalations"
          value={data.grievances.emergency_escalations}
          accent="text-amber-400"
          sub="Urgency = CRITICAL"
        />
        <StatCard
          label="Voice Calls"
          value={data.calls.total}
          sub={`${data.calls.successful} non-terminated`}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* SMS Delivery Breakdown */}
        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2">
              <MessageSquare className="w-4 h-4 text-sky-400" />
              SMS Delivery Status
            </h2>
            <span className="text-xs font-mono text-slate-400">{data.sms.total} total</span>
          </div>
          <div className="space-y-2 text-xs">
            {Object.keys(data.sms.by_status).length === 0 ? (
              <div className="text-slate-500">No SMS records dispatched yet.</div>
            ) : (
              Object.entries(data.sms.by_status).map(([st, count]) => (
                <div key={st} className="flex items-center justify-between py-1 border-b border-slate-800/70">
                  <span className="font-mono uppercase text-slate-300">{st}</span>
                  <span className="font-mono font-semibold text-slate-100">{count}</span>
                </div>
              ))
            )}
            <div className="pt-2 flex items-center justify-between text-[11px] text-slate-400">
              <span>Opted-out contacts</span>
              <span className="font-mono text-amber-300">{data.sms.opted_out_contacts}</span>
            </div>
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Webhook events processed</span>
              <span className="font-mono text-slate-200">{data.sms.webhook_events}</span>
            </div>
          </div>
        </div>

        {/* Provider Integration Status */}
        <div className="rounded border border-slate-800 bg-slate-900 p-4 lg:col-span-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
            <Radio className="w-4 h-4 text-sky-400" />
            Provider &amp; Subsystem Readiness
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {Object.entries(data.integrations).map(([key, val]) => {
              const isConfigured = val === 'configured' || val === 'local_static';
              return (
                <div
                  key={key}
                  className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                >
                  <span className="font-mono text-slate-300">{key}</span>
                  <span
                    className={`inline-flex items-center gap-1 font-mono text-[11px] uppercase ${
                      isConfigured ? 'text-emerald-400' : 'text-amber-300'
                    }`}
                  >
                    {isConfigured ? (
                      <CheckCircle2 className="w-3.5 h-3.5" />
                    ) : (
                      <AlertTriangle className="w-3.5 h-3.5" />
                    )}
                    {val}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
            <PhoneCall className="w-4 h-4 text-sky-400" />
            Recent Grievances / Calls
          </h2>
          {data.recent_activity.complaints.length === 0 ? (
            <div className="text-xs text-slate-500">No recent complaints recorded.</div>
          ) : (
            <div className="divide-y divide-slate-800 text-xs">
              {data.recent_activity.complaints.map((c) => (
                <div key={c.id} className="py-2 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono text-slate-200">
                      #{c.id} · {c.department}
                    </div>
                    <div className="text-[11px] text-slate-400 truncate">
                      session: {c.session_id || 'n/a'}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="inline-block rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] uppercase text-slate-200">
                      {c.status}
                    </span>
                    {c.urgency && (
                      <div className="text-[10px] font-mono text-amber-300 mt-0.5">{c.urgency}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
            <MessageSquare className="w-4 h-4 text-sky-400" />
            Recent SMS Dispatches
          </h2>
          {data.recent_activity.sms.length === 0 ? (
            <div className="text-xs text-slate-500">No recent SMS dispatches.</div>
          ) : (
            <div className="divide-y divide-slate-800 text-xs">
              {data.recent_activity.sms.map((s) => (
                <div key={s.id} className="py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="font-mono text-slate-200">{s.ticket_id}</div>
                    <div className="text-[11px] text-slate-400">{s.to_number}</div>
                  </div>
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] uppercase text-sky-300">
                    {s.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
