import { useCallback, useEffect, useRef, useState } from 'react';
import { Inviter, Registerer, SessionState, UserAgent } from 'sip.js';
import { apiClient } from '../api/client';

export type WebRTCStatus =
  | 'DISCONNECTED'
  | 'REGISTERING'
  | 'REGISTERED'
  | 'CONNECTING'
  | 'RINGING'
  | 'CONNECTED'
  | 'ENDED'
  | 'ERROR';

export type MicPermissionState = 'unknown' | 'prompt' | 'granted' | 'denied';
export type AudioStatusState = 'idle' | 'live' | 'muted' | 'blocked';

export function useWebRTCPhone() {
  const [status, setStatus] = useState<WebRTCStatus>('DISCONNECTED');
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [micPermission, setMicPermission] = useState<MicPermissionState>('unknown');
  const [audioStatus, setAudioStatus] = useState<AudioStatusState>('idle');
  const [dialedTarget, setDialedTarget] = useState<string>('3000');

  const uaRef = useRef<UserAgent | null>(null);
  const regRef = useRef<Registerer | null>(null);
  const sessionRef = useRef<Inviter | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const localStreamRef = useRef<MediaStream | null>(null);

  const cleanupMedia = useCallback(() => {
    const s = sessionRef.current;
    if (s && s.sessionDescriptionHandler) {
      const pc = (s.sessionDescriptionHandler as unknown as { peerConnection?: RTCPeerConnection })
        .peerConnection;
      pc?.getSenders().forEach((sender) => sender.track?.stop());
    }
    localStreamRef.current?.getTracks().forEach((t) => t.stop());
    localStreamRef.current = null;
    if (audioRef.current) {
      audioRef.current.srcObject = null;
    }
    sessionRef.current = null;
    setMuted(false);
    setAudioStatus('idle');
  }, []);

  const teardownClient = useCallback(async () => {
    cleanupMedia();
    try {
      await regRef.current?.unregister();
    } catch {
      // ignore
    }
    try {
      await uaRef.current?.stop();
    } catch {
      // ignore
    }
    regRef.current = null;
    uaRef.current = null;
  }, [cleanupMedia]);

  useEffect(() => {
    return () => {
      void teardownClient();
    };
  }, [teardownClient]);

  const startWebRTCCall = useCallback(
    async (targetNumber = '3000') => {
      const cleanTarget = (targetNumber || '3000').trim().replace(/[^0-9+*#]/g, '') || '3000';
      setDialedTarget(cleanTarget);
      setError(null);
      setStatus('REGISTERING');

      // 1. Verify microphone permission before SIP invite
      if (typeof navigator !== 'undefined' && navigator.mediaDevices?.getUserMedia) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
          localStreamRef.current = stream;
          setMicPermission('granted');
        } catch (permErr) {
          setMicPermission('denied');
          setAudioStatus('blocked');
          setStatus('ERROR');
          setError(
            permErr instanceof Error
              ? `Microphone permission denied: ${permErr.message}`
              : 'Microphone access is required for browser calling.'
          );
          return false;
        }
      }

      try {
        await teardownClient();

        const cfg = (await apiClient.get('/api/v1/calls/webrtc-config')).data as {
          ws_url: string;
          sip_domain: string;
          extension: string;
          authorization_user: string;
          password: string;
          target_uri: string;
          ice_servers: RTCIceServer[];
        };

        const wsUrl = (import.meta.env.VITE_SIP_WS_URL || cfg.ws_url).trim();
        const sipDomain = (import.meta.env.VITE_SIP_DOMAIN || cfg.sip_domain).trim();
        const extension = (import.meta.env.VITE_SIP_EXTENSION || cfg.extension).trim();

        const uri = UserAgent.makeURI(`sip:${extension}@${sipDomain}`);
        if (!uri) throw new Error('Invalid SIP URI configuration');

        const ua = new UserAgent({
          uri,
          authorizationUsername: cfg.authorization_user || extension,
          authorizationPassword: cfg.password,
          transportOptions: { server: wsUrl },
          sessionDescriptionHandlerFactoryOptions: {
            peerConnectionConfiguration: { iceServers: cfg.ice_servers },
          },
        });
        uaRef.current = ua;
        await ua.start();

        const registerer = new Registerer(ua);
        regRef.current = registerer;
        await registerer.register();
        setStatus('REGISTERED');

        const targetUriStr = `sip:${cleanTarget}@${sipDomain}`;
        const target = UserAgent.makeURI(targetUriStr);
        if (!target) throw new Error(`Invalid target SIP URI: ${targetUriStr}`);

        const inviter = new Inviter(ua, target, {
          sessionDescriptionHandlerOptions: { constraints: { audio: true, video: false } },
        });
        sessionRef.current = inviter;
        setStatus('CONNECTING');

        inviter.stateChange.addListener((state) => {
          if (state === SessionState.Established) {
            setStatus('CONNECTED');
            setAudioStatus('live');
            const sdh = inviter.sessionDescriptionHandler as unknown as {
              peerConnection?: RTCPeerConnection;
            };
            const pc = sdh?.peerConnection;
            if (pc) {
              const remoteStream = new MediaStream();
              pc.getReceivers().forEach((r) => {
                if (r.track) remoteStream.addTrack(r.track);
              });
              if (!audioRef.current) {
                audioRef.current = new Audio();
                audioRef.current.autoplay = true;
              }
              audioRef.current.srcObject = remoteStream;
              audioRef.current.play().catch(() => {
                setAudioStatus('blocked');
              });
            }
          } else if (state === SessionState.Terminated) {
            cleanupMedia();
            setStatus('ENDED');
          }
        });

        await inviter.invite({
          requestDelegate: {
            onTrying: () => setStatus('CONNECTING'),
            onProgress: () => setStatus('RINGING'),
            onReject: (res) => {
              setError(`Call rejected (${res.message.statusCode} ${res.message.reasonPhrase || ''})`.trim());
              cleanupMedia();
              setStatus('ERROR');
            },
          },
        });
        return true;
      } catch (err) {
        cleanupMedia();
        setError(err instanceof Error ? err.message : 'WebRTC connection failed');
        setStatus('ERROR');
        return false;
      }
    },
    [cleanupMedia, teardownClient]
  );

  const toggleMute = useCallback(() => {
    const s = sessionRef.current;
    const sdh = s?.sessionDescriptionHandler as unknown as {
      peerConnection?: RTCPeerConnection;
    };
    const next = !muted;
    sdh?.peerConnection?.getSenders().forEach((sender) => {
      if (sender.track) sender.track.enabled = !next;
    });
    localStreamRef.current?.getAudioTracks().forEach((t) => {
      t.enabled = !next;
    });
    setMuted(next);
    setAudioStatus(next ? 'muted' : 'live');
  }, [muted]);

  const endCall = useCallback(async () => {
    const s = sessionRef.current;
    if (s) {
      try {
        if (s.state === SessionState.Established) await s.bye();
        else await s.cancel();
      } catch {
        // ignore
      }
    }
    cleanupMedia();
    setStatus('ENDED');
  }, [cleanupMedia]);

  const reconnect = useCallback(async () => {
    await teardownClient();
    return startWebRTCCall(dialedTarget);
  }, [dialedTarget, startWebRTCCall, teardownClient]);

  return {
    status,
    error,
    muted,
    micPermission,
    audioStatus,
    dialedTarget,
    startWebRTCCall,
    toggleMute,
    endCall,
    reconnect,
  };
}
