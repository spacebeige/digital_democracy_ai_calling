import { AlertOctagon, CheckCircle2, Lock, Megaphone } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../api/client';
import type { OpsOverview } from '../types/api';

export function CampaignsPage() {
  const { data } = useQuery<OpsOverview>({
    queryKey: ['ops-overview'],
    queryFn: async () => (await apiClient.get<OpsOverview>('/api/v1/ops/overview')).data,
  });

  const twilioStatus = data?.integrations?.twilio_sms || 'unknown';

  return (
    <div className="space-y-6">
      <div className="rounded border border-amber-800/60 bg-amber-950/30 p-4 text-xs text-amber-200 flex items-start gap-3">
        <AlertOctagon className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <div className="font-semibold uppercase tracking-wider">
            Bulk Campaign Dispatch Restricted — Regulatory &amp; Technical Gate
          </div>
          <p className="mt-1 text-amber-200/80">
            Neither V4 nor V4_SMS implements an outbound bulk campaign scheduler. Political or promotional SMS
            campaigns are strictly prohibited without DLT Principal Entity (PE) registration, approved Sender IDs,
            DLT template IDs, explicit citizen opt-in, and legal authorization.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-3 text-xs">
          <h2 className="font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2">
            <Megaphone className="w-4 h-4 text-sky-400" />
            Supported Transactional Dispatch
          </h2>
          <p className="text-slate-400">
            Approved single-recipient grievance ticket acknowledgments (<span className="font-mono">/sms/send-ticket</span>)
            are operational with E.164 normalization, <span className="font-mono">Idempotency-Key</span> deduplication,
            and <span className="font-mono">ConsentRecord</span> opt-out enforcement.
          </p>
          <div className="rounded bg-slate-950 border border-slate-800 p-3 font-mono text-[11px] space-y-1">
            <div>Twilio Mode: <span className="text-sky-300">{twilioStatus}</span></div>
            <div>Opted-Out Contacts Blocked: <span className="text-amber-300">{data?.sms.opted_out_contacts ?? 0}</span></div>
          </div>
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-2.5 text-xs">
          <h2 className="font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2">
            <Lock className="w-4 h-4 text-slate-400" />
            Mandatory Pre-Dispatch Gates
          </h2>
          {[
            'Recipient explicit opt-in verified in ConsentRecord',
            'India DLT PE ID, Header, and Template ID registered',
            'Provider authorization (no political/unsolicited bulk SMS via Twilio)',
            'Per-tenant rate limiting & Idempotency-Key deduplication active',
            'Admin approval workflow logged in AuditLog',
          ].map((item) => (
            <div key={item} className="flex items-center gap-2 text-slate-300">
              <CheckCircle2 className="w-3.5 h-3.5 text-slate-500 shrink-0" />
              <span>{item}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
