import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { PhoneCall, Send } from 'lucide-react';
import { apiClient } from '../api/client';
import type { ComplaintRecord, PaginatedResponse } from '../types/api';

export function VoiceOperationsPage() {
  const [language, setLanguage] = useState('');
  const [urgency, setUrgency] = useState('');
  const [selected, setSelected] = useState<ComplaintRecord | null>(null);

  // SmartRouter & Post-Call Analysis tester
  const [transcriptInput, setTranscriptInput] = useState('');
  const [routeLang, setRouteLang] = useState('en');
  const [routeResult, setRouteResult] = useState<string | null>(null);
  const [analysisResult, setAnalysisResult] = useState<string | null>(null);
  const [toolError, setToolError] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery<PaginatedResponse<ComplaintRecord>>({
    queryKey: ['ops-calls', language, urgency],
    queryFn: async () => {
      const params = new URLSearchParams({ skip: '0', limit: '50' });
      if (language) params.set('language', language);
      if (urgency) params.set('urgency', urgency);
      return (await apiClient.get<PaginatedResponse<ComplaintRecord>>(`/api/v1/ops/calls?${params}`)).data;
    },
  });

  const handleRouteTest = async (e: React.FormEvent) => {
    e.preventDefault();
    setToolError(null);
    setRouteResult(null);
    setAnalysisResult(null);
    try {
      const r = await apiClient.post('/v1/router/route-call', {
        transcript: transcriptInput,
        language: routeLang,
      });
      setRouteResult(JSON.stringify(r.data, null, 2));

      const a = await apiClient.post('/api/v1/analysis/analyze-call', {
        call_id: `ui-${Date.now()}`,
        session_id: `sess-${Date.now()}`,
        transcript: transcriptInput,
        call_duration_seconds: 30,
        detected_language: routeLang,
      });
      setAnalysisResult(JSON.stringify(a.data, null, 2));
    } catch (err) {
      setToolError(err instanceof Error ? err.message : 'Voice pipeline test failed');
    }
  };

  return (
    <div className="space-y-6">
      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
          <PhoneCall className="w-4 h-4 text-sky-400" />
          Call &amp; Transcript History
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Languages</option>
            <option value="en">English (en)</option>
            <option value="hi">Hindi (hi)</option>
            <option value="mr">Marathi (mr)</option>
            <option value="hinglish">Hinglish</option>
          </select>
          <select
            value={urgency}
            onChange={(e) => setUrgency(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Urgencies</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
        </div>
      </div>

      {/* Table + Detail */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded border border-slate-800 bg-slate-900 overflow-hidden">
          {isLoading ? (
            <div className="p-4 text-xs text-slate-400 font-mono">Loading call records...</div>
          ) : error ? (
            <div className="p-4 text-xs text-red-300">
              {error instanceof Error ? error.message : 'Failed to load calls'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-950/70 text-[11px] font-mono uppercase text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="px-3 py-2.5">ID / Session</th>
                    <th className="px-3 py-2.5">Department</th>
                    <th className="px-3 py-2.5">Lang</th>
                    <th className="px-3 py-2.5">Urgency</th>
                    <th className="px-3 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {(data?.items || []).length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                        No call records found.
                      </td>
                    </tr>
                  ) : (
                    data?.items.map((item) => (
                      <tr
                        key={item.id}
                        onClick={() => setSelected(item)}
                        className={`cursor-pointer hover:bg-slate-800/50 ${
                          selected?.id === item.id ? 'bg-slate-800/80' : ''
                        }`}
                      >
                        <td className="px-3 py-2 font-mono">
                          <div className="text-slate-200">#{item.id}</div>
                          <div className="text-[10px] text-slate-400 truncate max-w-[140px]">
                            {item.session_id || item.phone_number || 'n/a'}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-slate-200">{item.department}</td>
                        <td className="px-3 py-2 font-mono text-slate-300">{item.language || '-'}</td>
                        <td className="px-3 py-2 font-mono">
                          <span
                            className={
                              item.urgency === 'CRITICAL'
                                ? 'text-red-400 font-semibold'
                                : item.urgency === 'HIGH'
                                  ? 'text-amber-300'
                                  : 'text-slate-300'
                            }
                          >
                            {item.urgency || '-'}
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono uppercase text-[11px] text-slate-300">
                          {item.status}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Transcript &amp; Analysis Detail
          </h3>
          {!selected ? (
            <p className="text-xs text-slate-500">Select a call row to inspect transcript, emotion, and routing.</p>
          ) : (
            <div className="space-y-2.5 text-xs">
              <div>
                <div className="text-[10px] font-mono uppercase text-slate-400">Transcript / Issue</div>
                <div className="mt-1 rounded bg-slate-950 p-2.5 text-slate-200 border border-slate-800">
                  {selected.issue}
                </div>
              </div>
              {selected.summary && (
                <div>
                  <div className="text-[10px] font-mono uppercase text-slate-400">AI Summary</div>
                  <div className="mt-1 text-slate-300">{selected.summary}</div>
                </div>
              )}
              <div className="grid grid-cols-2 gap-2 pt-1 font-mono text-[11px]">
                <div>Emotion: <span className="text-slate-200">{selected.emotion || 'n/a'}</span></div>
                <div>Urgency Score: <span className="text-slate-200">{selected.urgency_score ?? 'n/a'}</span></div>
                <div>Category: <span className="text-slate-200">{selected.category || 'n/a'}</span></div>
                <div>Abuse Flag: <span className="text-slate-200">{String(selected.vulgarity_detected)}</span></div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* SmartRouter + Post-Call Analysis Console */}
      <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          SmartRouter &amp; Post-Call Analysis Diagnostic (`/v1/router/route-call` + `/api/v1/analysis/analyze-call`)
        </h3>
        <form onSubmit={handleRouteTest} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            required
            value={transcriptInput}
            onChange={(e) => setTranscriptInput(e.target.value)}
            placeholder="Enter sample call transcript (e.g., Water pipeline broken in Ward 4)..."
            className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
          />
          <select
            value={routeLang}
            onChange={(e) => setRouteLang(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
          >
            <option value="en">en</option>
            <option value="hi">hi</option>
            <option value="mr">mr</option>
          </select>
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-4 py-2 text-xs font-semibold text-white"
          >
            <Send className="w-3.5 h-3.5" />
            Analyze
          </button>
        </form>
        {toolError && <div className="text-xs text-red-300">{toolError}</div>}
        {(routeResult || analysisResult) && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {routeResult && (
              <pre className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-64">
                {routeResult}
              </pre>
            )}
            {analysisResult && (
              <pre className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-64">
                {analysisResult}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
