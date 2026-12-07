# Browser WebRTC Calling (`2001` → `3000`)

- **Frontend**: `frontend/src/hooks/useWebRTCPhone.ts` (SIP.js `UserAgent`, `Registerer`, `Inviter`) and `frontend/src/pages/CitizenPortalPage.tsx`.
- **Asterisk**: Endpoint `[2001]` in `asterisk/pjsip.conf` (`webrtc = yes`, `dtls_auto_generate_cert = yes`, `ice_support = yes`, `media_encryption = dtls`, `use_avpf = yes`, `rtcp_mux = yes`, `context = awaaz-browser`) and `icesupport = yes` in `asterisk/rtp.conf`.
- **Config Endpoint**: `GET /api/v1/calls/webrtc-config` returns `ws_url`, `sip_domain`, `extension`, `ice_servers`, and `target_uri`.
- **Production WSS**: Terminate TLS at Nginx/reverse proxy (`wss://<domain>/asterisk-ws` → `http://asterisk:8088/ws`) and ensure UDP RTP (`10000-10020`) is reachable.
