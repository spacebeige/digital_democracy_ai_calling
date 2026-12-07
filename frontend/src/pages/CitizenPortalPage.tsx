import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  MessageSquare,
  Mic,
  MicOff,
  PhoneCall,
  PhoneForwarded,
  PhoneOff,
  RefreshCw,
  Search,
  Send,
  Shield,
  Ticket,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { useWebRTCPhone } from '../hooks/useWebRTCPhone';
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

interface SchemeItem {
  scheme_id: string;
  official_name: string;
  description: string;
  department: string;
  state: string;
  benefits: string;
  application_url: string;
  official_source_url: string;
  last_verified_at?: string;
}

export function CitizenPortalPage() {
  const webrtc = useWebRTCPhone();

  // Interactive Voice Session fallback & transcript mirror
  const [callActive, setCallActive] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [detectedLang, setDetectedLang] = useState('en');
  const [durationSec, setDurationSec] = useState(0);
  const [dialNumber, setDialNumber] = useState('3000');
  const [utteranceInput, setUtteranceInput] = useState('');
  const [turns, setTurns] = useState<TurnItem[]>([]);
  const [congestionError, setCongestionError] = useState<string | null>(null);

  // Ticket & SMS Side Panel
  const [ticketInfo, setTicketInfo] = useState<{
    ticket_id: string;
    department: string;
    summary: string;
    language: string;
    sms_status: string;
    destination_masked: string;
  } | null>(null);

  // Option 2: Callback Request
  const [destType, setDestType] = useState<'mobile_number' | 'sip_extension'>('mobile_number');
  const [destination, setDestination] = useState('');
  const [cbLang, setCbLang] = useState('en');
  const [cbReason, setCbReason] = useState('');
  const [cbTime, setCbTime] = useState('As soon as possible');
  const [cbConsent, setCbConsent] = useState(false);
  const [cbStatus, setCbStatus] = useState<string | null>(null);
  const [offlineQueue, setOfflineQueue] = useState<QueuedCallbackItem[]>([]);

  // Scheme Discovery
  const [schemeQuery, setSchemeQuery] = useState('');
  const [schemeState, setSchemeState] = useState('Maharashtra');
  const [schemes, setSchemes] = useState<SchemeItem[]>([]);
  const [schemeLoading, setSchemeLoading] = useState(false);

  useEffect(() => {
    listOfflineCallbacks().then(setOfflineQueue).catch(() => {});
    apiClient
      .get('/api/v1/schemes/search?q=scholarship&state=Maharashtra')
      .then((r) => setSchemes((r.data.schemes || []).slice(0, 4)))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!callActive && webrtc.status !== 'CONNECTED') return;
    const id = window.setInterval(() => setDurationSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [callActive, webrtc.status]);

  const handleStartCall = async (targetOverride?: string) => {
    const target = (typeof targetOverride === 'string' ? targetOverride : dialNumber).trim() || '3000';
    setDialNumber(target);
    setCongestionError(null);
    setTicketInfo(null);
    setDurationSec(0);
    // Start SIP.js WebRTC call to Asterisk (:8088/ws -> target) AND open transcript session
    webrtc.startWebRTCCall(target).catch(() => {});
    try {
      const createRes = await apiClient.post('/api/v1/voice/sessions', {
        language: 'en',
        channel: 'browser_webrtc',
      });
      const sid = createRes.data.session_id as string;
      await apiClient.post(`/api/v1/voice/sessions/${sid}/start`);
      setSessionId(sid);
      setCallActive(true);
      setTurns([
        {
          speaker: 'assistant',
          text: 'Hello, welcome to AWAAZ. Please speak or type your civic issue or government scheme question.',
          lang: 'en',
        },
      ]);
    } catch {
      setCongestionError(
        'AWAAZ is experiencing temporary call congestion. Your callback request can be saved securely. Our service can contact you once the connection is available.'
      );
    }
  };

  const handleEndCall = async () => {
    await webrtc.endCall();
    if (sessionId) {
      try {
        await apiClient.post(`/api/v1/voice/sessions/${sessionId}/end`, { interrupted: false });
      } catch {
        // best effort
      }
    }
    setCallActive(false);
  };

  const handleSendUtterance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId || !utteranceInput.trim()) return;
    const text = utteranceInput.trim();
    setUtteranceInput('');
    setTurns((prev) => [...prev, { speaker: 'citizen', text, lang: detectedLang }]);
    try {
      const res = await apiClient.post(`/api/v1/voice/sessions/${sessionId}/turn`, {
        transcript: text,
      });
      const lang = res.data.detected_language || 'en';
      setDetectedLang(lang);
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
    } catch {
      setCongestionError('Temporary network interruption. You can retry or request a callback.');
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
    const payload = {
      request_uuid: reqUuid,
      idempotency_key: `idem-${reqUuid}`,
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

  const handleSearchSchemes = async (e: React.FormEvent) => {
    e.preventDefault();
    setSchemeLoading(true);
    try {
      const r = await apiClient.get(
        `/api/v1/schemes/search?q=${encodeURIComponent(schemeQuery || 'scheme')}&state=${encodeURIComponent(schemeState)}`
      );
      setSchemes(r.data.schemes || []);
    } finally {
      setSchemeLoading(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      {/* Split Hero */}
      <section className="awaaz-card grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        <div className="lg:col-span-7 space-y-3">
          <div
            className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-[11px] font-bold uppercase tracking-wider"
            style={{ backgroundColor: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            Multilingual Voice Governance · Hindi · Marathi · English
          </div>
          <h1 className="font-editorial text-4xl md:text-5xl leading-tight">
            Your voice. Your government services. One conversation.
          </h1>
          <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
            Report civic problems, discover verified government schemes, and receive assistance in
            your preferred language.
          </p>
        </div>

        <div className="lg:col-span-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 gap-3">
          <button
            type="button"
            onClick={() => handleStartCall()}
            className="flex items-center justify-between px-5 py-4 awaaz-control text-left transition-opacity hover:opacity-95"
            style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
          >
            <div>
              <div className="text-xs font-bold uppercase tracking-wider">1. Call the Service</div>
              <div className="text-[11px] opacity-80 mt-0.5">Browser WebRTC voice assistant</div>
            </div>
            <PhoneCall className="w-5 h-5 shrink-0" />
          </button>

          <a
            href="#callback-section"
            className="flex items-center justify-between px-5 py-4 awaaz-control text-left"
            style={{
              backgroundColor: 'var(--secondary)',
              color: 'var(--secondary-fg)',
              border: '1px solid var(--border)',
            }}
          >
            <div>
              <div className="text-xs font-bold uppercase tracking-wider">2. Have the Service Call Me</div>
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Schedule an automated callback
              </div>
            </div>
            <PhoneForwarded className="w-5 h-5 shrink-0" />
          </a>
        </div>
      </section>

      {congestionError && (
        <div
          className="awaaz-card flex flex-wrap items-center justify-between gap-3 text-xs"
          style={{ borderColor: 'var(--warning)', color: 'var(--warning)' }}
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{congestionError}</span>
          </div>
          <button
            type="button"
            onClick={() => handleStartCall()}
            className="px-3.5 py-2 awaaz-control font-semibold"
            style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
          >
            Try Browser Calling Again
          </button>
        </div>
      )}

      {/* Main Two-Column Operational Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Browser WebRTC & Conversation */}
        <div className="lg:col-span-2 awaaz-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <PhoneCall className="w-4 h-4" />
              Browser Voice Session
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
              <span className="px-2.5 py-1 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                WEBRTC: {webrtc.status}
              </span>
              <span className="px-2.5 py-1 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                MIC: {webrtc.micPermission}
              </span>
              <span className="px-2.5 py-1 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                AUDIO: {webrtc.audioStatus}
              </span>
              <span className="px-2.5 py-1 rounded-full" style={{ backgroundColor: 'var(--secondary)' }}>
                LANG: {detectedLang}
              </span>
              <span className="px-2.5 py-1 rounded-full tabular-nums" style={{ backgroundColor: 'var(--secondary)' }}>
                {String(Math.floor(durationSec / 60)).padStart(2, '0')}:{String(durationSec % 60).padStart(2, '0')}
              </span>
            </div>
          </div>

          {/* Browser Telephone Dialer Controls */}
          <div
            className="flex flex-wrap items-center gap-2 p-3 awaaz-control"
            style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
          >
            <input
              type="text"
              aria-label="Dial extension or number"
              value={dialNumber}
              onChange={(e) => setDialNumber(e.target.value)}
              placeholder="3000 (AI) or 2000 (Echo)"
              className="flex-1 min-w-[160px] awaaz-control px-3 py-2 text-sm font-mono focus:outline-none"
              style={{ backgroundColor: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-primary)' }}
            />
            <button
              type="button"
              onClick={() => handleStartCall('3000')}
              className="px-2.5 py-2 awaaz-control text-xs font-mono font-semibold"
              style={{ backgroundColor: 'var(--secondary)', color: 'var(--secondary-fg)' }}
            >
              3000 AI
            </button>
            <button
              type="button"
              onClick={() => handleStartCall('2000')}
              className="px-2.5 py-2 awaaz-control text-xs font-mono font-semibold"
              style={{ backgroundColor: 'var(--secondary)', color: 'var(--secondary-fg)' }}
            >
              2000 Echo
            </button>
            <button
              type="button"
              onClick={() => handleStartCall()}
              className="inline-flex items-center gap-1.5 px-4 py-2 awaaz-control text-xs font-bold uppercase tracking-wider"
              style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
            >
              <PhoneCall className="w-3.5 h-3.5" />
              Dial
            </button>
            {webrtc.status === 'ERROR' && (
              <button
                type="button"
                onClick={() => webrtc.reconnect()}
                className="inline-flex items-center gap-1.5 px-3 py-2 awaaz-control text-xs font-semibold"
                style={{ backgroundColor: 'var(--secondary)', color: 'var(--warning)' }}
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Reconnect
              </button>
            )}
          </div>

          {webrtc.error && (
            <div className="text-xs px-3 py-2 awaaz-control" style={{ backgroundColor: 'var(--secondary)', color: 'var(--warning)' }}>
              WebRTC transport note: {webrtc.error} (text/session turn mode remains active below)
            </div>
          )}

          {(callActive || webrtc.status === 'CONNECTED') && (
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={webrtc.toggleMute}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 awaaz-control font-semibold"
                style={{ backgroundColor: 'var(--secondary)', color: 'var(--secondary-fg)' }}
              >
                {webrtc.muted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                {webrtc.muted ? 'Unmute Mic' : 'Mute Mic'}
              </button>
              <button
                type="button"
                onClick={handleEndCall}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 awaaz-control font-semibold text-white"
                style={{ backgroundColor: 'var(--error)' }}
              >
                <PhoneOff className="w-3.5 h-3.5" />
                End Call
              </button>
            </div>
          )}

          <div
            className="h-56 overflow-y-auto awaaz-control p-4 space-y-2.5 text-xs"
            style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
          >
            {turns.length === 0 ? (
              <div style={{ color: 'var(--text-secondary)' }}>
                Select "Call the Service" above to connect via browser WebRTC and start speaking.
              </div>
            ) : (
              turns.map((t, i) => (
                <div key={i} className="leading-relaxed">
                  <span
                    className="font-mono uppercase text-[10px] font-bold mr-2"
                    style={{ color: t.speaker === 'citizen' ? 'var(--info)' : 'var(--success)' }}
                  >
                    [{t.speaker}]
                  </span>
                  <span>{t.text}</span>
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
                placeholder="Type or speak (Hindi, Marathi, English, Hinglish)..."
                className="flex-1 awaaz-control px-3.5 py-2.5 text-xs focus:outline-none"
                style={{
                  backgroundColor: 'var(--surface-elevated)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-primary)',
                }}
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 px-4 py-2.5 awaaz-control font-semibold"
                style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
              >
                <Send className="w-3.5 h-3.5" />
                Send
              </button>
            </form>
          )}
        </div>

        {/* Callback Request + SMS Panel */}
        <div id="callback-section" className="space-y-6">
          <div className="awaaz-card space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <PhoneForwarded className="w-4 h-4" />
              Request a Callback
            </div>

            <form onSubmit={handleRequestCallback} className="space-y-2.5 text-xs">
              <select
                value={destType}
                onChange={(e) => setDestType(e.target.value as 'mobile_number' | 'sip_extension')}
                className="w-full awaaz-control px-3 py-2"
                style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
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
                className="w-full awaaz-control px-3 py-2 font-mono"
                style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
              />
              <select
                value={cbLang}
                onChange={(e) => setCbLang(e.target.value)}
                className="w-full awaaz-control px-3 py-2"
                style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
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
                className="w-full awaaz-control px-3 py-2"
                style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
              />
              <input
                type="text"
                value={cbTime}
                onChange={(e) => setCbTime(e.target.value)}
                placeholder="Preferred time"
                className="w-full awaaz-control px-3 py-2"
                style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
              />
              <label className="flex items-start gap-2 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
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
                className="w-full awaaz-control py-2.5 font-bold uppercase tracking-wider"
                style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
              >
                Submit Callback Request
              </button>
            </form>

            {cbStatus && (
              <div className="awaaz-control p-2.5 text-[11px] flex items-center gap-2" style={{ backgroundColor: 'var(--secondary)' }}>
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--success)' }} />
                <span>{cbStatus}</span>
              </div>
            )}

            {offlineQueue.length > 0 && (
              <div className="pt-2 space-y-1.5 text-[11px]" style={{ borderTop: '1px solid var(--border)' }}>
                <div className="flex items-center justify-between font-semibold" style={{ color: 'var(--warning)' }}>
                  <span>Offline Queue ({offlineQueue.length})</span>
                  <button type="button" onClick={handleSyncQueue} className="inline-flex items-center gap-1">
                    <RefreshCw className="w-3 h-3" />
                    Sync
                  </button>
                </div>
                {offlineQueue.map((q) => (
                  <div key={q.request_uuid} className="px-2 py-1 rounded font-mono text-[10px]" style={{ backgroundColor: 'var(--secondary)' }}>
                    {q.destination} · {q.sync_status}
                  </div>
                ))}
              </div>
            )}
          </div>

          {ticketInfo && (
            <div className="awaaz-card space-y-2 text-xs" style={{ borderColor: 'var(--success)' }}>
              <div className="flex items-center gap-2 font-bold uppercase tracking-wider" style={{ color: 'var(--success)' }}>
                <MessageSquare className="w-4 h-4" />
                SMS Notification Status
              </div>
              <div className="space-y-1 text-[11px]">
                <div className="flex items-center gap-1 font-mono font-bold">
                  <Ticket className="w-3.5 h-3.5" />
                  {ticketInfo.ticket_id}
                </div>
                <div>Department: {ticketInfo.department}</div>
                <div>Language: {ticketInfo.language}</div>
                <div>Summary: {ticketInfo.summary}</div>
                <div>
                  Status: <strong className="font-mono">{ticketInfo.sms_status}</strong>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Government Scheme Discovery */}
      <section className="awaaz-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
            <BookOpen className="w-4 h-4" />
            Verified Government Schemes
          </div>
          <form onSubmit={handleSearchSchemes} className="flex flex-wrap gap-2 text-xs">
            <input
              type="text"
              value={schemeQuery}
              onChange={(e) => setSchemeQuery(e.target.value)}
              placeholder="Search schemes (housing, scholarship, farmer)..."
              className="awaaz-control px-3 py-1.5"
              style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
            />
            <select
              value={schemeState}
              onChange={(e) => setSchemeState(e.target.value)}
              className="awaaz-control px-3 py-1.5"
              style={{ backgroundColor: 'var(--surface-elevated)', border: '1px solid var(--border)' }}
            >
              <option value="Maharashtra">Maharashtra</option>
              <option value="ALL">All India</option>
            </select>
            <button
              type="submit"
              disabled={schemeLoading}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 awaaz-control font-semibold"
              style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
            >
              <Search className="w-3.5 h-3.5" />
              Search
            </button>
          </form>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {schemes.map((s) => (
            <div key={s.scheme_id} className="awaaz-card-elevated space-y-2 text-xs">
              <div className="font-semibold text-sm">{s.official_name}</div>
              <p className="text-[11px] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                {s.description}
              </p>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px]">
                <span className="font-medium">{s.department || s.state}</span>
                <a
                  href={s.official_source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-semibold underline"
                >
                  Official Source
                  <ExternalLink className="w-3 h-3" />
                </a>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* How AWAAZ Works + Privacy */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        <div className="awaaz-card space-y-1.5">
          <div className="font-bold uppercase tracking-wider">1. Speak Naturally</div>
          <p style={{ color: 'var(--text-secondary)' }}>
            Call via browser WebRTC or Zoiper SIP in Hindi, Marathi, English, or Hinglish.
          </p>
        </div>
        <div className="awaaz-card space-y-1.5">
          <div className="font-bold uppercase tracking-wider">2. Verified Routing</div>
          <p style={{ color: 'var(--text-secondary)' }}>
            Discover official government schemes or register confirmed grievances with unique tickets.
          </p>
        </div>
        <div className="awaaz-card space-y-1.5">
          <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider">
            <Shield className="w-3.5 h-3.5" />
            3. Privacy &amp; Consent
          </div>
          <p style={{ color: 'var(--text-secondary)' }}>
            Callbacks and SMS notifications require explicit citizen consent and RBAC protection.
          </p>
        </div>
      </section>
    </div>
  );
}
