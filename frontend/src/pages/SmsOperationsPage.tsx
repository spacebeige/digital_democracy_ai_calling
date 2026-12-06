import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageSquare, Send } from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import type { PaginatedResponse, SendTicketSmsResponse, SmsHistoryItem } from '../types/api';

export function SmsOperationsPage() {
  const { hasRole } = useAuth();
  const qc = useQueryClient();
  const canDispatch = hasRole('ADMIN', 'OPERATOR');

  const [to, setTo] = useState('');
  const [ticketId, setTicketId] = useState('');
  const [customText, setCustomText] = useState('Your grievance has been registered.');
  const [qrLink, setQrLink] = useState('');
  const [includeQr, setIncludeQr] = useState(false);
  const [dryRun, setDryRun] = useState(true);
  const [dispatchResp, setDispatchResp] = useState<SendTicketSmsResponse | null>(null);
  const [dispatchErr, setDispatchErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const [statusFilter, setStatusFilter] = useState('');

  const smsHealth = useQuery({
    queryKey: ['sms-health'],
    queryFn: async () => (await apiClient.get('/sms/health')).data,
  });

  const history = useQuery<PaginatedResponse<SmsHistoryItem>>({
    queryKey: ['sms-history', statusFilter],
    queryFn: async () => {
      const params = new URLSearchParams({ skip: '0', limit: '50' });
      if (statusFilter) params.set('status', statusFilter);
      return (await apiClient.get<PaginatedResponse<SmsHistoryItem>>(`/sms/history?${params}`)).data;
    },
  });

  const handleDispatch = async (e: React.FormEvent) => {
    e.preventDefault();
    setDispatchErr(null);
    setDispatchResp(null);
    setSending(true);
    try {
      const idemKey = `ui-sms-${ticketId}-${Date.now()}`;
      const res = await apiClient.post<SendTicketSmsResponse>(
        '/sms/send-ticket',
        {
          to,
          ticket_id: ticketId,
          custom_text: customText,
          qr_link: qrLink || null,
          include_qr_image: includeQr,
          dry_run: dryRun,
        },
        { headers: { 'Idempotency-Key': idemKey } }
      );
      setDispatchResp(res.data);
      qc.invalidateQueries({ queryKey: ['sms-history'] });
      qc.invalidateQueries({ queryKey: ['ops-overview'] });
    } catch (err) {
      setDispatchErr(err instanceof Error ? err.message : 'SMS dispatch failed');
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* SMS Health */}
      {smsHealth.data && (
        <div className="rounded border border-slate-800 bg-slate-900 p-4 flex flex-wrap gap-4 text-xs font-mono">
          <span>Twilio Configured: <strong className="text-slate-100">{String(smsHealth.data.twilio_configured)}</strong></span>
          <span>Dry Run Default: <strong className="text-amber-300">{String(smsHealth.data.dry_run)}</strong></span>
          <span>S3 QR Enabled: <strong className="text-slate-100">{String(smsHealth.data.s3_qr_enabled)}</strong></span>
          <span>Strict Webhooks: <strong className="text-slate-100">{String(smsHealth.data.webhook_strict)}</strong></span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Dispatch Form */}
        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
            <MessageSquare className="w-4 h-4 text-sky-400" />
            Ticket SMS Dispatch
          </h2>
          {!canDispatch ? (
            <div className="text-xs text-slate-400">
              Read-only role: <span className="font-mono">ADMIN</span> or <span className="font-mono">OPERATOR</span> required to dispatch SMS.
            </div>
          ) : (
            <form onSubmit={handleDispatch} className="space-y-3 text-xs">
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Recipient Phone</label>
                <input
                  type="text"
                  required
                  value={to}
                  onChange={(e) => setTo(e.target.value)}
                  placeholder="+919876543210"
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Ticket ID</label>
                <input
                  type="text"
                  required
                  value={ticketId}
                  onChange={(e) => setTicketId(e.target.value)}
                  placeholder="TKT-2026-001"
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">Message Text</label>
                <textarea
                  rows={2}
                  required
                  value={customText}
                  onChange={(e) => setCustomText(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">QR Tracking Link (optional)</label>
                <input
                  type="url"
                  value={qrLink}
                  onChange={(e) => setQrLink(e.target.value)}
                  placeholder="https://example.gov.in/track/TKT-2026-001"
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div className="flex items-center gap-4">
                <label className="inline-flex items-center gap-1.5 text-slate-300">
                  <input type="checkbox" checked={includeQr} onChange={(e) => setIncludeQr(e.target.checked)} />
                  Include QR MMS
                </label>
                <label className="inline-flex items-center gap-1.5 text-amber-300">
                  <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
                  Dry Run
                </label>
              </div>
              <button
                type="submit"
                disabled={sending}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 py-2 font-semibold text-white disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                {sending ? 'Dispatching...' : 'Send Ticket SMS'}
              </button>
              {dispatchErr && (
                <div className="rounded border border-red-900/60 bg-red-950/30 p-2 text-red-200">{dispatchErr}</div>
              )}
              {dispatchResp && (
                <pre className="rounded bg-slate-950 border border-slate-800 p-2 text-[11px] font-mono text-emerald-300 overflow-x-auto">
                  {JSON.stringify(dispatchResp, null, 2)}
                </pre>
              )}
            </form>
          )}
        </div>

        {/* History Table */}
        <div className="lg:col-span-2 rounded border border-slate-800 bg-slate-900 overflow-hidden">
          <div className="p-3 border-b border-slate-800 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              SMS Delivery History ({history.data?.total ?? 0})
            </span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
            >
              <option value="">All Statuses</option>
              <option value="dry_run">dry_run</option>
              <option value="queued">queued</option>
              <option value="sent">sent</option>
              <option value="delivered">delivered</option>
              <option value="failed">failed</option>
            </select>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-3 py-2">Ticket</th>
                  <th className="px-3 py-2">Recipient</th>
                  <th className="px-3 py-2">SID</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {(history.data?.items || []).length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-6 text-center text-slate-500">No SMS records found.</td>
                  </tr>
                ) : (
                  history.data?.items.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-800/40">
                      <td className="px-3 py-2 font-mono text-slate-200">{row.ticket_id}</td>
                      <td className="px-3 py-2 font-mono text-slate-300">{row.to_number}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-400">{row.message_sid || '-'}</td>
                      <td className="px-3 py-2 font-mono uppercase text-[11px]">
                        <span className={row.status === 'failed' ? 'text-red-400' : 'text-sky-300'}>
                          {row.status}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono text-red-300">{row.error_code || '-'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
