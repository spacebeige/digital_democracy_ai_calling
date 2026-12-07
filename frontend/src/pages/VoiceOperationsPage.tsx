import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Mic, PhoneCall, PhoneForwarded, PhoneOff, Play, Radio, Send, Square, Ticket } from 'lucide-react';
import { apiClient } from '../api/client';
import type { ComplaintRecord, PaginatedResponse } from '../types/api';

interface SessionTurnMsg {
  id: number;
  turn_number: number;
  speaker_id: string;
  original_transcript: string;
  response_text: string | null;
  detected_language: string | null;
}

interface GrievanceState {
  intent: string;
  department: string;
  service: string;
  location: { ward?: string | null; locality?: string | null; landmark?: string | null };
  duration?: string | null;
  urgency: string;
  issue_summary?: string | null;
  missing_information: string[];
  conversation_status: string;
  submission_status: string;
  ticket_number?: string | null;
}

export function VoiceOperationsPage() {
  const qc = useQueryClient();
  const [language, setLanguage] = useState('');
  const [urgency, setUrgency] = useState('');
  const [selected, setSelected] = useState<ComplaintRecord | null>(null);

  // Interactive Voice Session state
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionStatus, setSessionStatus] = useState<string>('IDLE');
  const [sessionLang, setSessionLang] = useState<string>('en');
  const [resumeTicket, setResumeTicket] = useState('');
  const [turnInput, setTurnInput] = useState('');
  const [grievanceState, setGrievanceState] = useState<GrievanceState | null>(null);
  const [sessionHistory, setSessionHistory] = useState<SessionTurnMsg[]>([]);
  const [sessionErr, setSessionErr] = useState<string | null>(null);

  // SmartRouter & Post-Call Analysis tester
  const [transcriptInput, setTranscriptInput] = useState('');
  const [routeLang, setRouteLang] = useState('en');
  const [routeResult, setRouteResult] = useState<string | null>(null);
  const [analysisResult, setAnalysisResult] = useState<string | null>(null);
  const [toolError, setToolError] = useState<string | null>(null);

  // Local Asterisk & Zoiper VoIP Telemetry + Outbound State
  const [outboundExt, setOutboundExt] = useState('1002');
  const [outboundMode, setOutboundMode] = useState('multilingual_assistant');
  const [outboundContext, setOutboundContext] = useState('');
  const [voipErr, setVoipErr] = useState<string | null>(null);
  const [originating, setOriginating] = useState(false);

  const { data: voipStatus } = useQuery<{
    asterisk_reachable: boolean;
    ari_connected: boolean;
    asterisk_version?: string;
    registered_extensions: Array<{ extension: string; technology: string; state: string }>;
  }>({
    queryKey: ['voip-status'],
    queryFn: async () => (await apiClient.get('/api/v1/calls/status')).data,
    refetchInterval: 4000,
  });

  const { data: voipCalls } = useQuery<{
    total: number;
    items: Array<{
      call_id: string;
      channel_id: string;
      session_id: string;
      caller_extension: string;
      destination_extension: string;
      direction: string;
      state: string;
      duration_seconds: number;
      language?: string;
      workflow?: string;
      department?: string | null;
      ticket_number?: string | null;
    }>;
  }>({
    queryKey: ['voip-active-calls'],
    queryFn: async () => (await apiClient.get('/api/v1/calls/active')).data,
    refetchInterval: 3000,
  });

  const handleOriginateCall = async (e: React.FormEvent) => {
    e.preventDefault();
    setVoipErr(null);
    setOriginating(true);
    try {
      await apiClient.post('/api/v1/calls/originate', {
        destination_extension: outboundExt,
        conversation_mode: outboundMode,
        initial_context: outboundContext.trim() || null,
      });
      setOutboundContext('');
      qc.invalidateQueries({ queryKey: ['voip-active-calls'] });
      qc.invalidateQueries({ queryKey: ['voip-status'] });
    } catch (err) {
      setVoipErr(err instanceof Error ? err.message : 'Outbound originate failed');
    } finally {
      setOriginating(false);
    }
  };

  const handleHangupVoip = async (callId: string) => {
    setVoipErr(null);
    try {
      await apiClient.post(`/api/v1/calls/${callId}/hangup`);
      qc.invalidateQueries({ queryKey: ['voip-active-calls'] });
      qc.invalidateQueries({ queryKey: ['voip-status'] });
    } catch (err) {
      setVoipErr(err instanceof Error ? err.message : 'Hangup failed');
    }
  };

  const handleStartSession = async () => {
    setSessionErr(null);
    try {
      const createRes = await apiClient.post('/api/v1/voice/sessions', {
        language: 'en',
        channel: 'web_voice',
        resume_ticket_number: resumeTicket.trim() || null,
      });
      const sid = createRes.data.session_id as string;
      const startRes = await apiClient.post(`/api/v1/voice/sessions/${sid}/start`);
      setSessionId(sid);
      setSessionStatus(startRes.data.status);
      setSessionLang(startRes.data.language);
      setGrievanceState(createRes.data.grievance);
      setSessionHistory([]);
    } catch (err) {
      setSessionErr(err instanceof Error ? err.message : 'Failed to start session');
    }
  };

  const handleSendTurn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId || !turnInput.trim()) return;
    setSessionErr(null);
    setSessionStatus('PROCESSING');
    try {
      const res = await apiClient.post(`/api/v1/voice/sessions/${sessionId}/turn`, {
        transcript: turnInput.trim(),
      });
      setTurnInput('');
      setSessionStatus(res.data.session_status);
      setSessionLang(res.data.detected_language);
      setGrievanceState(res.data.grievance);
      const hist = await apiClient.get(`/api/v1/voice/sessions/${sessionId}/history`);
      setSessionHistory(hist.data.messages || []);
      qc.invalidateQueries({ queryKey: ['ops-calls'] });
      qc.invalidateQueries({ queryKey: ['ops-overview'] });
    } catch (err) {
      setSessionStatus('LISTENING');
      setSessionErr(err instanceof Error ? err.message : 'Turn failed');
    }
  };

  const handleEndSession = async () => {
    if (!sessionId) return;
    setSessionErr(null);
    try {
      const res = await apiClient.post(`/api/v1/voice/sessions/${sessionId}/end`, { interrupted: false });
      setSessionStatus(res.data.status);
    } catch (err) {
      setSessionErr(err instanceof Error ? err.message : 'Failed to end session');
    }
  };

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
      {/* Asterisk + Zoiper Local VoIP Telemetry & Outbound Calling */}
      <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <Radio className="w-4 h-4 text-emerald-400" />
            Local VoIP Telephony (Asterisk PJSIP + ARI + Zoiper)
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
            <span className="rounded bg-slate-950 border border-slate-800 px-2.5 py-1 text-slate-300">
              ASTERISK:{' '}
              <strong className={voipStatus?.asterisk_reachable ? 'text-emerald-400' : 'text-red-400'}>
                {voipStatus?.asterisk_reachable ? `ONLINE (${voipStatus.asterisk_version || 'ARI'})` : 'OFFLINE'}
              </strong>
            </span>
            <span className="rounded bg-slate-950 border border-slate-800 px-2.5 py-1 text-slate-300">
              ARI:{' '}
              <strong className={voipStatus?.ari_connected ? 'text-emerald-400' : 'text-amber-400'}>
                {voipStatus?.ari_connected ? 'CONNECTED' : 'DISCONNECTED'}
              </strong>
            </span>
            {(voipStatus?.registered_extensions || []).map((ext) => (
              <span
                key={ext.extension}
                className="rounded bg-slate-950 border border-slate-800 px-2 py-1 text-slate-300"
              >
                EXT {ext.extension}:{' '}
                <strong className={ext.state === 'online' ? 'text-emerald-400' : 'text-slate-500'}>
                  {ext.state.toUpperCase()}
                </strong>
              </span>
            ))}
          </div>
        </div>

        <form onSubmit={handleOriginateCall} className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={outboundExt}
            onChange={(e) => setOutboundExt(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100 font-mono"
          >
            <option value="1002">Zoiper Android (1002)</option>
            <option value="1001">Zoiper MacBook (1001)</option>
            <option value="1003">Test Endpoint (1003)</option>
          </select>
          <select
            value={outboundMode}
            onChange={(e) => setOutboundMode(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
          >
            <option value="multilingual_assistant">Multilingual Assistant</option>
            <option value="grievance_followup">Grievance Follow-up</option>
            <option value="scheme_outreach">Scheme Outreach</option>
          </select>
          <input
            type="text"
            value={outboundContext}
            onChange={(e) => setOutboundContext(e.target.value)}
            placeholder="Optional initial context..."
            className="flex-1 min-w-[200px] rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
          />
          <button
            type="submit"
            disabled={originating}
            className="inline-flex items-center gap-1.5 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3 py-1.5 font-medium text-white"
          >
            <PhoneForwarded className="w-3.5 h-3.5" />
            {originating ? 'Originating...' : 'Originate Call'}
          </button>
        </form>

        {voipErr && <div className="text-xs text-red-400">{voipErr}</div>}

        {(voipCalls?.items || []).length > 0 && (
          <div className="overflow-x-auto rounded border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950 text-slate-400 font-mono uppercase text-[10px]">
                <tr>
                  <th className="px-3 py-2">Direction</th>
                  <th className="px-3 py-2">Ext</th>
                  <th className="px-3 py-2">State</th>
                  <th className="px-3 py-2">Duration</th>
                  <th className="px-3 py-2">Lang</th>
                  <th className="px-3 py-2">Workflow / Dept</th>
                  <th className="px-3 py-2">Ticket</th>
                  <th className="px-3 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 text-slate-200">
                {voipCalls!.items.map((c) => (
                  <tr key={c.call_id}>
                    <td className="px-3 py-2 font-mono uppercase">{c.direction}</td>
                    <td className="px-3 py-2 font-mono">
                      {c.caller_extension} → {c.destination_extension}
                    </td>
                    <td className="px-3 py-2 font-mono text-sky-300">{c.state}</td>
                    <td className="px-3 py-2 font-mono">{c.duration_seconds}s</td>
                    <td className="px-3 py-2 font-mono">{c.language || 'en'}</td>
                    <td className="px-3 py-2">
                      {c.workflow || 'general'}
                      {c.department ? ` · ${c.department}` : ''}
                    </td>
                    <td className="px-3 py-2 font-mono text-emerald-300">{c.ticket_number || '—'}</td>
                    <td className="px-3 py-2">
                      {!['COMPLETED', 'FAILED', 'CANCELLED', 'NO_ANSWER', 'BUSY'].includes(c.state) && (
                        <button
                          type="button"
                          onClick={() => handleHangupVoip(c.call_id)}
                          className="inline-flex items-center gap-1 rounded bg-red-600/80 hover:bg-red-500 px-2 py-1 text-[11px] text-white"
                        >
                          <PhoneOff className="w-3 h-3" />
                          Hangup
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Live Session-Based Grievance Console */}
      <div className="rounded border border-slate-800 bg-slate-900 p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <Mic className="w-4 h-4 text-sky-400" />
            Session-Based Multilingual Voice &amp; Grievance Console
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
            <span className="rounded bg-slate-950 border border-slate-800 px-2.5 py-1 text-slate-300">
              STATE: <strong className="text-sky-300">{sessionStatus}</strong>
            </span>
            <span className="rounded bg-slate-950 border border-slate-800 px-2.5 py-1 text-slate-300">
              LANG: <strong className="text-emerald-300">{sessionLang}</strong>
            </span>
            {grievanceState?.ticket_number && (
              <span className="inline-flex items-center gap-1 rounded bg-emerald-950/60 border border-emerald-800 px-2.5 py-1 text-emerald-300">
                <Ticket className="w-3.5 h-3.5" />
                {grievanceState.ticket_number}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="text"
            value={resumeTicket}
            onChange={(e) => setResumeTicket(e.target.value)}
            placeholder="Optional: Resume ticket (e.g. DD-WAT-2026-000001)"
            className="w-72 rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100 font-mono"
          />
          <button
            type="button"
            onClick={handleStartSession}
            className="inline-flex items-center gap-1.5 rounded bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 font-semibold text-white"
          >
            <Play className="w-3.5 h-3.5" />
            Start Conversation
          </button>
          {sessionId && sessionStatus !== 'COMPLETED' && (
            <button
              type="button"
              onClick={handleEndSession}
              className="inline-flex items-center gap-1.5 rounded bg-red-700 hover:bg-red-600 px-3 py-1.5 font-semibold text-white"
            >
              <Square className="w-3.5 h-3.5" />
              End Conversation
            </button>
          )}
          {sessionId && (
            <span className="text-[11px] font-mono text-slate-400">ID: {sessionId}</span>
          )}
        </div>

        {sessionErr && (
          <div className="rounded border border-red-900/60 bg-red-950/30 p-2 text-xs text-red-200">{sessionErr}</div>
        )}

        {sessionId && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 space-y-3">
              <div className="rounded bg-slate-950 border border-slate-800 p-3 max-h-60 overflow-y-auto space-y-2 text-xs">
                {sessionHistory.length === 0 ? (
                  <div className="text-slate-500">Session active. Speak or enter a citizen turn below.</div>
                ) : (
                  sessionHistory.map((m) => (
                    <div key={m.id} className="space-y-1 border-b border-slate-800/60 pb-2 last:border-0">
                      <div className="text-slate-200">
                        <span className="font-mono text-sky-400">[{m.speaker_id} · {m.detected_language}]</span>{' '}
                        {m.original_transcript}
                      </div>
                      {m.response_text && (
                        <div className="text-emerald-300 pl-3">
                          <span className="font-mono text-[10px] uppercase">AWAAZ:</span> {m.response_text}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>

              {sessionStatus !== 'COMPLETED' && (
                <form onSubmit={handleSendTurn} className="flex gap-2">
                  <input
                    type="text"
                    required
                    value={turnInput}
                    onChange={(e) => setTurnInput(e.target.value)}
                    placeholder="Citizen utterance (EN / HI / MR / Hinglish) or 'yes' to confirm, 'stop' to end..."
                    className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-4 py-2 text-xs font-semibold text-white"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Send Turn
                  </button>
                </form>
              )}
            </div>

            <div className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] font-mono text-slate-300 space-y-1">
              <div className="text-slate-400 uppercase font-semibold mb-1">Structured Grievance State</div>
              <div>Intent: {grievanceState?.intent || '-'}</div>
              <div>Department: {grievanceState?.department || '-'}</div>
              <div>Ward: {grievanceState?.location?.ward || '-'}</div>
              <div>Locality: {grievanceState?.location?.locality || '-'}</div>
              <div>Duration: {grievanceState?.duration || '-'}</div>
              <div>Urgency: {grievanceState?.urgency || '-'}</div>
              <div>Conv Status: {grievanceState?.conversation_status || '-'}</div>
              <div>Submission: {grievanceState?.submission_status || '-'}</div>
              <div>Missing: {(grievanceState?.missing_information || []).join(', ') || 'none'}</div>
            </div>
          </div>
        )}
      </div>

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
