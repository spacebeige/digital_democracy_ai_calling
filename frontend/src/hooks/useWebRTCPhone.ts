import { useCallback, useEffect, useRef, useState } from 'react';
import { Inviter, Registerer, SessionState, UserAgent } from 'sip.js';
import { apiClient } from '../api/client';

export type WebRTCStatus =
  | 'DISCONNECTED'
  | 'REGISTERING'
  | 'REGISTERED'
  | 'CALLING'
  | 'CONNECTED'
  | 'ENDED'
  | 'ERROR';

export function useWebRTCPhone() {
  const [status, setStatus] = useState<WebRTCStatus>('DISCONNECTED');
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);

  const uaRef = useRef<UserAgent | null>(null);
  const regRef = useRef<Registerer | null>(null);
  const sessionRef = useRef<Inviter | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const cleanupMedia = useCallback(() => {
    const s = sessionRef.current;
    if (s && s.sessionDescriptionHandler) {
      const pc = (s.sessionDescriptionHandler as unknown as { peerConnection?: RTCPeerConnection })
        .peerConnection;
      pc?.getSenders().forEach((sender) => sender.track?.stop());
    }
    sessionRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      cleanupMedia();
      regRef.current?.unregister().catch(() => {});
      uaRef.current?.stop().catch(() => {});
    };
  }, [cleanupMedia]);

  const startWebRTCCall = useCallback(async () => {
    setError(null);
    setStatus('REGISTERING');
    try {
      const cfg = (await apiClient.get('/api/v1/calls/webrtc-config')).data as {
        ws_url: string;
        sip_domain: string;
        extension: string;
        authorization_user: string;
        password: string;
        target_uri: string;
        ice_servers: RTCIceServer[];
      };

      const uri = UserAgent.makeURI(`sip:${cfg.extension}@${cfg.sip_domain}`);
      if (!uri) throw new Error('Invalid SIP URI configuration');

      const ua = new UserAgent({
        uri,
        authorizationUsername: cfg.authorization_user,
        authorizationPassword: cfg.password,
        transportOptions: { server: cfg.ws_url },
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

      const target = UserAgent.makeURI(cfg.target_uri);
      if (!target) throw new Error('Invalid target SIP URI');

      const inviter = new Inviter(ua, target, {
        sessionDescriptionHandlerOptions: { constraints: { audio: true, video: false } },
      });
      sessionRef.current = inviter;
      setStatus('CALLING');

      inviter.stateChange.addListener((state) => {
        if (state === SessionState.Established) {
          setStatus('CONNECTED');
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
            audioRef.current.play().catch(() => {});
          }
        } else if (state === SessionState.Terminated) {
          cleanupMedia();
          setStatus('ENDED');
        }
      });

      await inviter.invite();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'WebRTC connection failed');
      setStatus('ERROR');
      return false;
    }
  }, [cleanupMedia]);

  const toggleMute = useCallback(() => {
    const s = sessionRef.current;
    const sdh = s?.sessionDescriptionHandler as unknown as {
      peerConnection?: RTCPeerConnection;
    };
    const next = !muted;
    sdh?.peerConnection?.getSenders().forEach((sender) => {
      if (sender.track) sender.track.enabled = !next;
    });
    setMuted(next);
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

  return { status, error, muted, startWebRTCCall, toggleMute, endCall };
}
