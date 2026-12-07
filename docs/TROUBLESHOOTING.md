# AWAAZ Troubleshooting & Diagnostic Matrix

| Symptom | Likely Cause | Diagnostic Command / Log | Fix |
|---|---|---|---|
| Microphone not detected / browser denied | `getUserMedia` blocked or no audio device | Browser console / `MIC: denied` pill | Allow mic permission in browser settings & reload |
| Android Zoiper permission denied | Android OS mic permission off | Android App Settings → Zoiper | Grant Microphone permission and re-test `2000` echo |
| SIP endpoint unavailable | Zoiper not registered on `:5060` | `docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"` | Verify host LAN IP, port `5060`, UDP, user `1002` |
| RTP packets not received / one-way audio | NAT / `external_media_address` mismatch or blocked UDP `10000-10020` | `core show channels verbose` + `[AUDIO_RX_SILENCE]` | Verify `local_net`, `external_media_address`, `rtp_symmetric=yes` |
| No incoming audio in AWAAZ | AudioSocket not listening or wrong `ASTERISK_EXTERNAL_MEDIA_HOST` | `lsof -nP -iTCP:8090 -sTCP:LISTEN` | Start `live_conversation.py --sip` and check `:8090` |
| AudioSocket EOF | Premature hangup or `0x00` sent on handshake | `[AUDIO_SOCKET_CLOSED]` in logs | Ensure `0x00` is never sent as handshake ack |
| ARI authentication failure | `.env` mismatch with `asterisk/ari.conf` | `[ARI] HTTP authentication failed (401 Unauthorized)` | Align `ASTERISK_ARI_USERNAME` / `ASTERISK_ARI_PASSWORD` |
| WebRTC ICE failure | `icesupport = no` or blocked UDP RTP / non-WSS on HTTPS | Browser `chrome://webrtc-internals` | Set `icesupport = yes` in `rtp.conf`, use `wss://` on HTTPS |
| VAD not detecting speech | Low mic gain or `rms < 50` | `[AUDIO_RX_RMS] ... [AUDIO_RX_SILENCE]` | Check mic volume; verify `16kHz` resampling |
| Whisper / NLP / TTS timeout | Missing/rate-limited `GROQ_API_KEY` or `SARVAM_API_KEY` | `[CALL] Provider timeout` / `[TTS_DONE] ok=False` | Check API keys & quotas in `.env` |
| Playback failure | `awaaz/media` not mounted to `/var/lib/asterisk/sounds/ai-generated` | `Play sound returned no playback_id` | Verify Docker volume mount & permissions |
| Ticket duplication | Re-submitting after registration | `conversation_status == "registered"` | Handled by `voice_session_service.py` state guard |
| SMS failure / pending | Missing Twilio creds or local SIP extension (`1002`) | `SMSDeliveryRecord.status` (`PENDING_NO_MOBILE` / `dry_run` / `FAILED`) | Supply verified E.164 mobile & Twilio credentials |
