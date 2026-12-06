import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Users } from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import type { ContactConsentItem, PaginatedResponse } from '../types/api';

export function ContactsPage() {
  const { hasRole } = useAuth();
  const qc = useQueryClient();
  const canEdit = hasRole('ADMIN', 'OPERATOR');

  const [search, setSearch] = useState('');
  const [optOutFilter, setOptOutFilter] = useState<string>('');
  const [phoneInput, setPhoneInput] = useState('');
  const [optedOutInput, setOptedOutInput] = useState(false);
  const [reasonInput, setReasonInput] = useState('');
  const [err, setErr] = useState<string | null>(null);

  const contacts = useQuery<PaginatedResponse<ContactConsentItem>>({
    queryKey: ['sms-contacts', search, optOutFilter],
    queryFn: async () => {
      const params = new URLSearchParams({ skip: '0', limit: '50' });
      if (search.trim()) params.set('search', search.trim());
      if (optOutFilter !== '') params.set('opted_out', optOutFilter);
      return (await apiClient.get<PaginatedResponse<ContactConsentItem>>(`/sms/contacts?${params}`)).data;
    },
  });

  const handleSaveConsent = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await apiClient.post('/sms/contacts/consent', {
        phone_number: phoneInput,
        opted_in: !optedOutInput,
        opted_out: optedOutInput,
        reason: reasonInput || null,
      });
      setPhoneInput('');
      setReasonInput('');
      qc.invalidateQueries({ queryKey: ['sms-contacts'] });
      qc.invalidateQueries({ queryKey: ['ops-overview'] });
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Failed to update consent');
    }
  };

  return (
    <div className="space-y-6">
      {canEdit && (
        <div className="rounded border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 mb-3">
            Register / Update Contact Consent
          </h2>
          <form onSubmit={handleSaveConsent} className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
            <input
              type="text"
              required
              value={phoneInput}
              onChange={(e) => setPhoneInput(e.target.value)}
              placeholder="+919876543210"
              className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            />
            <input
              type="text"
              value={reasonInput}
              onChange={(e) => setReasonInput(e.target.value)}
              placeholder="Reason (optional)"
              className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            />
            <label className="inline-flex items-center gap-2 text-slate-300 px-2">
              <input
                type="checkbox"
                checked={optedOutInput}
                onChange={(e) => setOptedOutInput(e.target.checked)}
              />
              Mark Opted-Out (STOP)
            </label>
            <button type="submit" className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-2 font-semibold text-white">
              Save Consent
            </button>
          </form>
          {err && <div className="mt-2 text-xs text-red-300">{err}</div>}
        </div>
      )}

      <div className="rounded border border-slate-800 bg-slate-900 overflow-hidden">
        <div className="p-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
            <Users className="w-4 h-4 text-sky-400" />
            Contacts &amp; Consent Registry ({contacts.data?.total ?? 0})
          </span>
          <div className="flex gap-2 text-xs">
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search phone..."
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-200"
            />
            <select
              value={optOutFilter}
              onChange={(e) => setOptOutFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            >
              <option value="">All</option>
              <option value="false">Opted In</option>
              <option value="true">Opted Out</option>
            </select>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2">Phone (E.164)</th>
                <th className="px-3 py-2">Opted In</th>
                <th className="px-3 py-2">Opted Out</th>
                <th className="px-3 py-2">Reason</th>
                <th className="px-3 py-2">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {(contacts.data?.items || []).length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                    No consent records yet.
                  </td>
                </tr>
              ) : (
                contacts.data?.items.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-mono text-slate-200">{c.phone_number}</td>
                    <td className="px-3 py-2 font-mono text-emerald-400">{String(c.opted_in)}</td>
                    <td className="px-3 py-2 font-mono">
                      <span className={c.opted_out ? 'text-red-400 font-semibold' : 'text-slate-400'}>
                        {String(c.opted_out)}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-slate-300">{c.opt_out_reason || '-'}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-400">{c.updated_at || '-'}</td>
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
