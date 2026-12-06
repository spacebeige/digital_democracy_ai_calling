import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileText, Plus } from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import type { ComplaintRecord } from '../types/api';

export function GrievancesPage() {
  const { hasRole } = useAuth();
  const qc = useQueryClient();
  const canViewAll = hasRole('ADMIN', 'OPERATOR', 'ANALYST');
  const canUpdateStatus = hasRole('ADMIN', 'OPERATOR');

  const [statusFilter, setStatusFilter] = useState('');
  const [urgencyFilter, setUrgencyFilter] = useState('');
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<ComplaintRecord | null>(null);

  // Submit new grievance
  const [transcript, setTranscript] = useState('');
  const [phone, setPhone] = useState('');
  const [stateCode, setStateCode] = useState('MH');
  const [submitMsg, setSubmitMsg] = useState<string | null>(null);
  const [submitErr, setSubmitErr] = useState<string | null>(null);

  const complaints = useQuery<{ total: number; complaints: ComplaintRecord[] }>({
    queryKey: ['complaints', statusFilter, urgencyFilter],
    enabled: canViewAll,
    queryFn: async () => {
      const params = new URLSearchParams({ limit: '100' });
      if (statusFilter) params.set('status', statusFilter);
      if (urgencyFilter) params.set('urgency', urgencyFilter);
      return (await apiClient.get(`/api/v1/enhanced/complaints?${params}`)).data;
    },
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitErr(null);
    setSubmitMsg(null);
    try {
      const res = await apiClient.post(
        '/api/v1/enhanced/process-complaint',
        {
          transcript,
          language: 'en',
          phone_number: phone || null,
          state_code: stateCode,
        },
        { headers: { 'Idempotency-Key': `ui-grv-${Date.now()}` } }
      );
      setSubmitMsg(`Complaint #${res.data.complaint_id} submitted (${res.data.response_message})`);
      setTranscript('');
      if (canViewAll) {
        qc.invalidateQueries({ queryKey: ['complaints'] });
        qc.invalidateQueries({ queryKey: ['ops-overview'] });
      }
    } catch (err) {
      setSubmitErr(err instanceof Error ? err.message : 'Submission failed');
    }
  };

  const handleStatusChange = async (id: number, newStatus: string) => {
    await apiClient.patch(`/api/v1/enhanced/complaints/${id}/status?status=${encodeURIComponent(newStatus)}`);
    qc.invalidateQueries({ queryKey: ['complaints'] });
    qc.invalidateQueries({ queryKey: ['ops-overview'] });
    if (selected?.id === id) {
      setSelected({ ...selected, status: newStatus });
    }
  };

  const filtered = (complaints.data?.complaints || []).filter((c) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      c.issue.toLowerCase().includes(q) ||
      c.department.toLowerCase().includes(q) ||
      (c.phone_number || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      {/* Citizen / Operator Submission */}
      <div className="rounded border border-slate-800 bg-slate-900 p-4">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-2 mb-3">
          <Plus className="w-4 h-4 text-sky-400" />
          Submit Grievance (`/api/v1/enhanced/process-complaint`)
        </h2>
        <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <input
            type="text"
            required
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            placeholder="Describe the grievance..."
            className="md:col-span-2 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
          <input
            type="text"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="Phone (+91...)"
            className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
          <div className="flex gap-2">
            <input
              type="text"
              value={stateCode}
              onChange={(e) => setStateCode(e.target.value)}
              placeholder="MH"
              className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-2 text-slate-100 font-mono uppercase"
            />
            <button
              type="submit"
              className="flex-1 rounded bg-sky-600 hover:bg-sky-500 px-3 py-2 font-semibold text-white"
            >
              Submit
            </button>
          </div>
        </form>
        {submitMsg && <div className="mt-2 text-xs text-emerald-300">{submitMsg}</div>}
        {submitErr && <div className="mt-2 text-xs text-red-300">{submitErr}</div>}
      </div>

      {canViewAll && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 rounded border border-slate-800 bg-slate-900 overflow-hidden">
            <div className="p-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
                <FileText className="w-4 h-4 text-sky-400" />
                Complaints ({filtered.length})
              </span>
              <div className="flex flex-wrap gap-2 text-xs">
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search issue/dept..."
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-200"
                />
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
                >
                  <option value="">All Status</option>
                  <option value="pending">pending</option>
                  <option value="in_progress">in_progress</option>
                  <option value="resolved">resolved</option>
                  <option value="terminated">terminated</option>
                </select>
                <select
                  value={urgencyFilter}
                  onChange={(e) => setUrgencyFilter(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
                >
                  <option value="">All Urgency</option>
                  <option value="CRITICAL">CRITICAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="LOW">LOW</option>
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="px-3 py-2">ID</th>
                    <th className="px-3 py-2">Department</th>
                    <th className="px-3 py-2">Urgency</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {filtered.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-3 py-6 text-center text-slate-500">
                        No matching grievances.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((c) => (
                      <tr
                        key={c.id}
                        onClick={() => setSelected(c)}
                        className={`cursor-pointer hover:bg-slate-800/50 ${
                          selected?.id === c.id ? 'bg-slate-800/80' : ''
                        }`}
                      >
                        <td className="px-3 py-2 font-mono text-slate-200">#{c.id}</td>
                        <td className="px-3 py-2 text-slate-200">{c.department}</td>
                        <td className="px-3 py-2 font-mono text-amber-300">{c.urgency || '-'}</td>
                        <td className="px-3 py-2 font-mono uppercase text-[11px] text-slate-300">{c.status}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-3 text-xs">
            <h3 className="font-semibold uppercase tracking-wider text-slate-200">Complaint Detail</h3>
            {!selected ? (
              <p className="text-slate-500">Select a complaint to inspect or update status.</p>
            ) : (
              <div className="space-y-2.5">
                <div className="font-mono text-slate-300">
                  ID #{selected.id} · {selected.department}
                </div>
                <div className="rounded bg-slate-950 border border-slate-800 p-2.5 text-slate-200">
                  {selected.issue}
                </div>
                <div className="text-slate-400">Phone: <span className="font-mono text-slate-200">{selected.phone_number || 'n/a'}</span></div>
                {canUpdateStatus && (
                  <div className="pt-2">
                    <label className="block text-[10px] font-mono uppercase text-slate-400 mb-1">
                      Update Status
                    </label>
                    <select
                      value={selected.status}
                      onChange={(e) => handleStatusChange(selected.id, e.target.value)}
                      className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                    >
                      <option value="pending">pending</option>
                      <option value="in_progress">in_progress</option>
                      <option value="resolved">resolved</option>
                      <option value="terminated">terminated</option>
                    </select>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
