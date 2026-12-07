import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  MessageSquare,
  Mic,
  MicOff,
  PhoneCall,
  PhoneForwarded,
  PhoneOff,
  RefreshCw,
  Send,
  Ticket,
} from 'lucide-react';
import { apiClient } from '../api/client';
import {
  listOfflineCallbacks,
  type QueuedCallbackItem,
  saveOfflineCallback,
  syncOfflineCallbacks,
} from '../utils/offlineCallbackQueue';

interface TurnItem {
  speaker: 'citizen' | 'assistant';
  text: string;
  lang: string;
}

export function CitizenPortalPage() {
  // Option 1: Browser Call State
  const [callActive, setCallActive] = useState(false);
  const [muted, setMuted] = useState(false);
  const [micPermission, setMicPermission] = useState<'unknown' | 'granted' | 'denied'>('unknown');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [detectedLang, setDetectedLang] = useState('en');
  const [callState, setCallState] = useState<'IDLE' | 'LISTENING' | 'PROCESSING' | 'SPEAKING'>('IDLE');
  const [durationSec, setDurationSec] = useState(0);
  const [utteranceInput, setUtteranceInput] = useState('');
  const [turns, setTurns] = useState<TurnItem[]>([]);
  const [congestionError, setCongestionError] = useState<string | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  // Ticket & SMS Side Panel State
  const [ticketInfo, setTicketInfo] = useState<{
    ticket_id: string;
    department: string;
    summary: string;
    language: string;
    sms_status: string;
    destination_masked: string;
  } | null>(null);

  // Option 2: Callback Request State
  const [destType, setDestType] = useState<'mobile_number' | 'sip_extension'>('mobile_number');
  const [destination, setDestination] = useState('');
  const [cbLang, setCbLang] = useState('en');
  const [cbReason, setCbReason] = useState('');
  const [cbTime, setCbTime] = useState('As soon as possible');
  const [cbConsent, setCbConsent] = useState(false);
  const [cbStatus, setCbStatus] = useState<string | null>(null);
  const [offlineQueue, setOfflineQueue] = useState<QueuedCallbackItem[]>([]);

  useEffect(() => {
    listOfflineCallbacks().then(setOfflineQueue).catch(() => {});
  }, []);

  useEffect(() => {
    if (!callActive) return;
    const id = window.setInterval(() => setDurationSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [callActive]);

  const handleStartBrowserCall = async () => {
    setCongestionError(null);
    setTicketInfo(null);
    try {
      if (navigator.mediaDevices?.getUserMedia) {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        streamRef.current = stream;
        setMicPermission('granted');
      }
    } catch {
      setMicPermission('denied');
    }

    try {
      const createRes = await apiClient.post('/api/v1/voice/sessions', {
        language: 'en',
        channel: 'browser_webrtc',
      });
      const sid = createRes.data.session_id as string;
      await apiClient.post(`/api/v1/voice/sessions/${sid}/start`);
      setSessionId(sid);
      setCallActive(true);
      setCallState('LISTENING');
      setDurationSec(0);
      setTurns([
        {
          speaker: 'assistant',
          text: 'Hello, welcome to AWAAZ. Please describe your civic issue or government scheme enquiry.',
          lang: 'en',
        },
      ]);
    } catch {
      setCongestionError(
        'AWAAZ is experiencing temporary call congestion. Your callback request can be saved securely. Our service can contact you once the connection is available.'
      );
    }
  };

  const handleToggleMute = () => {
    const next = !muted;
    setMuted(next);
    streamRef.current?.getAudioTracks().forEach((t) => {
      t.enabled = !next;
    });
  };

  const handleEndBrowserCall = async () => {
    if (sessionId) {
      try {
        await apiClient.post(`/api/v1/voice/sessions/${sessionId}/end`, { interrupted: false });
      } catch {
        // best effort
      }
    }
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setCallActive(false);
    setCallState('IDLE');
  };

  const handleSendUtterance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId || !utteranceInput.trim()) return;
    const text = utteranceInput.trim();
    setUtteranceInput('');
    setCallState('PROCESSING');
    setTurns((prev) => [...prev, { speaker: 'citizen', text, lang: detectedLang }]);
    try {
      const res = await apiClient.post(`/api/v1/voice/sessions/${sessionId}/turn`, {
        transcript: text,
      });
      const lang = res.data.detected_language || 'en';
      setDetectedLang(lang);
      setCallState('SPEAKING');
      setTurns((prev) => [...prev, { speaker: 'assistant', text: res.data.response_text, lang }]);
      if (res.data.ticket_number) {
        setTicketInfo({
          ticket_id: res.data.ticket_number,
          department: res.data.grievance?.department || 'Assigned Department',
          summary: res.data.grievance?.issue_summary || text,
          language: lang,
          sms_status: res.data.sms_status || 'PENDING_NO_MOBILE',
          destination_masked: 'Verified channel / unavailable until mobile provided',
        });
      }
      setTimeout(() => setCallState('LISTENING'), 800);
    } catch {
      setCallState('LISTENING');
      setCongestionError(
        'AWAAZ is experiencing temporary call congestion. Your callback request can be saved securely.'
      );
    }
  };

  const handleRequestCallback = async (e: React.FormEvent) => {
    e.preventDefault();
    setCbStatus(null);
    if (!cbConsent) {
      setCbStatus('Explicit consent is required before requesting a callback.');
      return;
    }
    const reqUuid = crypto.randomUUID ? crypto.randomUUID() : `cb-${Date.now()}`;
    const idempKey = `idem-${reqUuid}`;
    const payload = {
      request_uuid: reqUuid,
      idempotency_key: idempKey,
      destination: destination.trim(),
      destination_type: destType,
      preferred_language: cbLang,
      reason: cbReason.trim(),
      preferred_time: cbTime,
      consent_given: true,
    };

    try {
      const res = await apiClient.post('/api/v1/callbacks', payload);
      setCbStatus(`Request received (${res.data.status}) · ID: ${res.data.request_uuid}`);
      setDestination('');
      setCbReason('');
    } catch {
      await saveOfflineCallback({
        ...payload,
        sync_status: 'QUEUED_LOCALLY',
        created_at: new Date().toISOString(),
      });
      setOfflineQueue(await listOfflineCallbacks());
      setCbStatus('Saved locally in offline queue (IndexedDB). Will sync when server is reachable.');
    }
  };

  const handleSyncQueue = async () => {
    const res = await syncOfflineCallbacks();
    setOfflineQueue(await listOfflineCallbacks());
    setCbStatus(`Offline sync complete: ${res.synced} registered, ${res.failed} pending.`);
  };

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div className="rounded border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-lg font-bold tracking-wide uppercase text-slate-100">
          AWAAZ — Citizen Assistance
        </h1>
        <p className="mt-1 text-xs text-slate-400">
          Access government services and report grievances through a multilingual AI assistant.
        </p>
      </div>

      {congestionError && (
        <div className="rounded border border-amber-800/70 bg-amber-950/40 p-4 text-xs text-amber-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span>{congestionError}</span>
          </div>
          <button
            type="button"
            onClick={handleStartBrowserCall}
            className="rounded bg-amber-700 hover:bg-amber-600 px-3 py-1.5 text-white font-medium"
          >
            Try Browser Calling Again
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Option 1: CALL THE SERVICE */}
        <div className="lg:col-span-2 rounded border border-slate-800 bg-slate-900 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-300">
              <PhoneCall className="w-4 h-4" />
              1. Call the Service (Browser WebRTC)
            </div>
            <div className="flex items-center gap-2 text-[11px] font-mono">
              <span className="rounded bg-slate-950 border border-slate-800 px-2 py-0.5 text-slate-300">
                STATE: {callState}
              </span>
              <span className="rounded bg-slate-950 border border-slate-800 px-2 py-0.5 text-emerald-300">
                LANG: {detectedLang}
              </span>
              <span className="rounded bg-slate-950 border border-slate-800 px-2 py-0.5 text-slate-300">
                {durationSec}s
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {!callActive ? (
              <button
                type="button"
                onClick={handleStartBrowserCall}
                className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-4 py-2 font-semibold text-white"
              >
                <PhoneCall className="w-3.5 h-3.5" />
                Start Browser Call
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={handleToggleMute}
                  className="inline-flex items-center gap-1.5 rounded bg-slate-800 hover:bg-slate-700 px-3 py-2 text-slate-200"
                >
                  {muted ? <MicOff className="w-3.5 h-3.5 text-amber-400" /> : <Mic className="w-3.5 h-3.5 text-emerald-400" />}
                  {muted ? 'Unmute' : 'Mute'}
                </button>
                <button
                  type="button"
                  onClick={handleEndBrowserCall}
                  className="inline-flex items-center gap-1.5 rounded bg-red-600 hover:bg-red-500 px-3 py-2 text-white"
                >
                  <PhoneOff className="w-3.5 h-3.5" />
                  End Call
                </button>
              </>
            )}
            <span className="text-[11px] text-slate-400 font-mono">
              Mic: {micPermission}
            </span>
          </div>

          <div className="h-56 overflow-y-auto rounded border border-slate-800 bg-slate-950 p-3 space-y-2 text-xs">
            {turns.length === 0 ? (
              <div className="text-slate-500">Click "Start Browser Call" to begin a session.</div>
            ) : (
              turns.map((t, i) => (
                <div key={i} className={t.speaker === 'citizen' ? 'text-sky-300' : 'text-emerald-300'}>
                  <span className="font-mono uppercase text-[10px] mr-2">[{t.speaker}]</span>
                  {t.text}
                </div>
              ))
            )}
          </div>

          {callActive && (
            <form onSubmit={handleSendUtterance} className="flex gap-2 text-xs">
              <input
                type="text"
                value={utteranceInput}
                onChange={(e) => setUtteranceInput(e.target.value)}
                placeholder="Speak or type your message (Hindi, Marathi, English, Hinglish)..."
                className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded bg-sky-600 hover:bg-sky-500 px-3 py-2 text-white font-medium"
              >
                <Send className="w-3.5 h-3.5" />
                Send
              </button>
            </form>
          )}
        </div>

        {/* Option 2: HAVE THE SERVICE CALL ME + SMS Side Panel */}
        <div className="space-y-6">
          <div className="rounded border border-slate-800 bg-slate-900 p-5 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              <PhoneForwarded className="w-4 h-4" />
              2. Have the Service Call Me
            </div>

            <form onSubmit={handleRequestCallback} className="space-y-2.5 text-xs">
              <select
                value={destType}
                onChange={(e) => setDestType(e.target.value as 'mobile_number' | 'sip_extension')}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              >
                <option value="mobile_number">Verified Mobile Number</option>
                <option value="sip_extension">Local Zoiper Extension (1002)</option>
              </select>
              <input
                type="text"
                required
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                placeholder={destType === 'mobile_number' ? '+919876543210' : '1002'}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100 font-mono"
              />
              <select
                value={cbLang}
                onChange={(e) => setCbLang(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              >
                <option value="en">English</option>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="mr">Marathi (मराठी)</option>
              </select>
              <input
                type="text"
                value={cbReason}
                onChange={(e) => setCbReason(e.target.value)}
                placeholder="Reason for callback (optional)"
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="text"
                value={cbTime}
                onChange={(e) => setCbTime(e.target.value)}
                placeholder="Preferred time"
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <label className="flex items-start gap-2 text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={cbConsent}
                  onChange={(e) => setCbConsent(e.target.checked)}
                  className="mt-0.5"
                />
                I explicitly consent to receive an automated AWAAZ callback.
              </label>
              <button
                type="submit"
                className="w-full rounded bg-emerald-600 hover:bg-emerald-500 py-2 font-semibold text-white"
              >
                Request Callback
              </button>
            </form>

            {cbStatus && (
              <div className="rounded border border-slate-800 bg-slate-950 p-2 text-[11px] text-slate-200 flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span>{cbStatus}</span>
              </div>
            )}

            {offlineQueue.length > 0 && (
              <div className="pt-2 border-t border-slate-800 space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between text-amber-300">
                  <span>Offline Queue ({offlineQueue.length})</span>
                  <button
                    type="button"
                    onClick={handleSyncQueue}
                    className="inline-flex items-center gap-1 text-sky-400 hover:text-sky-300"
                  >
                    <RefreshCw className="w-3 h-3" />
                    Sync Now
                  </button>
                </div>
                {offlineQueue.map((q) => (
                  <div key={q.request_uuid} className="rounded bg-slate-950 px-2 py-1 font-mono text-[10px] text-slate-400">
                    {q.destination} · {q.sync_status}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* SMS Notification Side Panel */}
          {ticketInfo && (
            <div className="rounded border border-emerald-900/60 bg-slate-900 p-4 space-y-2 text-xs">
              <div className="flex items-center gap-2 font-semibold uppercase tracking-wider text-emerald-300">
                <MessageSquare className="w-4 h-4" />
                SMS Notification Status
              </div>
              <div className="space-y-1 text-[11px] text-slate-300">
                <div className="flex items-center gap-1 font-mono text-emerald-300">
                  <Ticket className="w-3.5 h-3.5" />
                  {ticketInfo.ticket_id}
                </div>
                <div>Department: {ticketInfo.department}</div>
                <div>Language: {ticketInfo.language}</div>
                <div>Summary: {ticketInfo.summary}</div>
                <div>
                  Provider Status:{' '}
                  <strong className="font-mono text-amber-300">{ticketInfo.sms_status}</strong>
                </div>
                <div className="text-slate-400">Target: {ticketInfo.destination_masked}</div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
