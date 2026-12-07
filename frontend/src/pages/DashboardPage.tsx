import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, MessageSquare, PhoneCall, PhoneForwarded, Radio } from 'lucide-react';
import { apiClient } from '../api/client';
import type { OpsOverview } from '../types/api';

function StatCard({
  label,
  value,
  sub,
  tone = 'default',
}: {
  label: string;
  value: string | number;
  sub?: string;
  tone?: 'default' | 'success' | 'warning';
}) {
  const color =
    tone === 'success'
      ? 'var(--success)'
      : tone === 'warning'
      ? 'var(--warning)'
      : 'var(--text-primary)';
  return (
    <div className="awaaz-card">
      <div className="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
        {label}
      </div>
      <div className="mt-1.5 font-editorial text-4xl leading-none tabular-nums" style={{ color }}>
        {value}
      </div>
      {sub && (
        <div className="mt-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
          {sub}
        </div>
      )}
    </div>
  );
}

export function DashboardPage() {
  const { data, isLoading, error } = useQuery<OpsOverview>({
    queryKey: ['ops-overview'],
    queryFn: async () => (await apiClient.get<OpsOverview>('/api/v1/ops/overview')).data,
    refetchInterval: 30000,
  });

  const { data: voipStatus } = useQuery<{
    asterisk_reachable: boolean;
    ari_connected: boolean;
    asterisk_version?: string;
    registered_extensions: Array<{ extension: string; state: string }>;
  }>({
    queryKey: ['dashboard-voip-status'],
    queryFn: async () => (await apiClient.get('/api/v1/calls/status')).data,
    refetchInterval: 15000,
  });

  const { data: callbacks } = useQuery<{
    total: number;
    items: Array<{
      request_uuid: string;
      destination: string;
      preferred_language: string;
      status: string;
      attempts: number;
    }>;
  }>({
    queryKey: ['dashboard-callbacks'],
    queryFn: async () => (await apiClient.get('/api/v1/callbacks')).data,
    refetchInterval: 20000,
  });

  if (isLoading) {
    return (
      <div className="text-xs font-mono" style={{ color: 'var(--text-secondary)' }}>
        Loading operational telemetry...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="awaaz-card text-xs" style={{ borderColor: 'var(--error)', color: 'var(--error)' }}>
        Failed to load dashboard overview: {error instanceof Error ? error.message : 'Unknown error'}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Total Grievances" value={data.grievances.total} sub={`${data.grievances.open} open`} />
        <StatCard label="Resolved Grievances" value={data.grievances.resolved} tone="success" />
        <StatCard
          label="Emergency Escalations"
          value={data.grievances.emergency_escalations}
          tone="warning"
          sub="Urgency = CRITICAL"
        />
        <StatCard label="Voice Calls" value={data.calls.total} sub={`${data.calls.successful} active / completed`} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* SMS Delivery Breakdown */}
        <div className="awaaz-card space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase tracking-wider flex items-center gap-2">
              <MessageSquare className="w-4 h-4" />
              SMS Delivery Status
            </h2>
            <span className="text-xs font-mono" style={{ color: 'var(--text-secondary)' }}>
              {data.sms.total} total
            </span>
          </div>
          <div className="space-y-2 text-xs">
            {Object.keys(data.sms.by_status).length === 0 ? (
              <div style={{ color: 'var(--text-secondary)' }}>No SMS records dispatched yet.</div>
            ) : (
              Object.entries(data.sms.by_status).map(([st, count]) => (
                <div
                  key={st}
                  className="flex items-center justify-between py-1.5"
                  style={{ borderBottom: '1px solid var(--border)' }}
                >
                  <span className="font-mono uppercase">{st}</span>
                  <span className="font-mono font-bold">{count}</span>
                </div>
              ))
            )}
            <div className="pt-1 flex items-center justify-between text-[11px]" style={{ color: 'var(--text-secondary)' }}>
              <span>Opted-out contacts</span>
              <span className="font-mono font-semibold">{data.sms.opted_out_contacts}</span>
            </div>
            <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--text-secondary)' }}>
              <span>Webhook events processed</span>
              <span className="font-mono font-semibold">{data.sms.webhook_events}</span>
            </div>
          </div>
        </div>

        {/* Provider & Telephony System Health */}
        <div className="awaaz-card lg:col-span-2 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-bold uppercase tracking-wider flex items-center gap-2">
              <Radio className="w-4 h-4" />
              System Health &amp; Telephony Readiness
            </h2>
            <div className="flex items-center gap-2 text-[11px] font-mono">
              <span className="px-2.5 py-0.5 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                ASTERISK: {voipStatus?.asterisk_reachable ? 'ONLINE' : 'OFFLINE'}
              </span>
              <span className="px-2.5 py-0.5 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                ARI: {voipStatus?.ari_connected ? 'CONNECTED' : 'DISCONNECTED'}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {Object.entries(data.integrations).map(([key, val]) => {
              const isConfigured = val === 'configured' || val === 'local_static';
              return (
                <div
                  key={key}
                  className="flex items-center justify-between awaaz-control px-3.5 py-2.5 text-xs"
                  style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
                >
                  <span className="font-mono">{key}</span>
                  <span
                    className="inline-flex items-center gap-1 font-mono text-[11px] uppercase font-semibold"
                    style={{ color: isConfigured ? 'var(--success)' : 'var(--warning)' }}
                  >
                    {isConfigured ? <CheckCircle2 className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
                    {val}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Callback Queue + Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="awaaz-card space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase tracking-wider flex items-center gap-2">
              <PhoneForwarded className="w-4 h-4" />
              Callback Queue
            </h2>
            <span className="text-xs font-mono" style={{ color: 'var(--text-secondary)' }}>
              {callbacks?.total ?? 0} total
            </span>
          </div>
          {!callbacks || callbacks.items.length === 0 ? (
            <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              No callback requests queued.
            </div>
          ) : (
            <div className="divide-y text-xs" style={{ borderColor: 'var(--border)' }}>
              {callbacks.items.slice(0, 6).map((cb) => (
                <div key={cb.request_uuid} className="py-2 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono font-semibold truncate">{cb.destination}</div>
                    <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      lang: {cb.preferred_language} · attempts: {cb.attempts}
                    </div>
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full font-mono text-[10px] uppercase font-bold"
                    style={{ backgroundColor: 'var(--secondary)' }}
                  >
                    {cb.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="awaaz-card space-y-3">
          <h2 className="text-xs font-bold uppercase tracking-wider flex items-center gap-2">
            <PhoneCall className="w-4 h-4" />
            Recent Grievances / Calls
          </h2>
          {data.recent_activity.complaints.length === 0 ? (
            <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              No recent complaints recorded.
            </div>
          ) : (
            <div className="divide-y text-xs" style={{ borderColor: 'var(--border)' }}>
              {data.recent_activity.complaints.map((c) => (
                <div key={c.id} className="py-2 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono font-semibold">
                      #{c.id} · {c.department}
                    </div>
                    <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                      session: {c.session_id || 'n/a'}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="px-2 py-0.5 rounded-full font-mono text-[10px] uppercase" style={{ backgroundColor: 'var(--secondary)' }}>
                      {c.status}
                    </span>
                    {c.urgency && <div className="text-[10px] font-mono mt-0.5">{c.urgency}</div>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="awaaz-card space-y-3">
          <h2 className="text-xs font-bold uppercase tracking-wider flex items-center gap-2">
            <MessageSquare className="w-4 h-4" />
            Recent SMS Dispatches
          </h2>
          {data.recent_activity.sms.length === 0 ? (
            <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              No recent SMS dispatches.
            </div>
          ) : (
            <div className="divide-y text-xs" style={{ borderColor: 'var(--border)' }}>
              {data.recent_activity.sms.map((s) => (
                <div key={s.id} className="py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="font-mono font-semibold">{s.ticket_id}</div>
                    <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      {s.to_number}
                    </div>
                  </div>
                  <span className="px-2 py-0.5 rounded-full font-mono text-[10px] uppercase" style={{ backgroundColor: 'var(--secondary)' }}>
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
