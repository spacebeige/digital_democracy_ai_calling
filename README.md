# AWAAZ — Digital Democracy AI Calling & Citizen Grievance Platform

AWAAZ is a multilingual, voice-first civic grievance redressal and government scheme discovery platform. Citizens call from **Android Zoiper** (`1002`), the **Browser WebRTC Dialer** (`2001`), or receive **Automated Outbound Callbacks**. Every call enters **Asterisk 23.5 (PJSIP + ARI + AudioSocket)** and runs through a single canonical conversational engine (`awaaz/live_conversation.py --sip`) powered by **Groq Whisper STT**, **Groq `openai/gpt-oss-20b` NLP**, **Sarvam AI TTS**, **Neon PostgreSQL**, and **Twilio SMS**.

> **Canonical Engine Rule:** `awaaz/live_conversation.py --sip` is the sole authoritative voice/STT/NLP/TTS engine. Do **not** run `awaaz/main.py` as a parallel engine or start duplicate AudioSocket adapters.

---

## Component & Transition Tag Legend

| Tag | Responsibility |
|---|---|
| `[ANDROID_ZOIPER]` | Android SIP client (`1002`) |
| `[BROWSER_PHONE]` | Browser-based SIP.js WebRTC phone (`2001`) |
| `[MIC_CAPTURE]` | Client microphone input capture |
| `[MIC_ISOLATION]` | Per-session audio input isolation |
| `[NOISE_SUPPRESSION]` | Background noise reduction |
| `[ECHO_CANCELLATION]` | Acoustic echo prevention |
| `[VAD]` | Per-session voice activity detection (`VADProcessor`) |
| `[SIP_SIGNALING]` | SIP INVITE/REGISTER/BYE setup (`5060` UDP/TCP or WS/WSS) |
| `[RTP_MEDIA]` | Real-time RTP/DTLS-SRTP audio transport (`10000-10020/udp`) |
| `[ASTERISK_PBX]` | Asterisk 23.5 PBX call & bridge control |
| `[PJSIP_ENDPOINT]` | PJSIP endpoint, auth, AOR & NAT config |
| `[ARI]` | Asterisk REST Interface (`8088`, private) |
| `[AUDIOSOCKET_RX]` | Incoming AudioSocket PCM frames (`8090`, private) |
| `[AUDIOSOCKET_TX]` | Outgoing response audio / playback |
| `[STT]` | Groq Whisper speech recognition |
| `[NLP]` | Groq `openai/gpt-oss-20b` complaint understanding |
| `[DEPARTMENT_ROUTER]` | Department mapping & SLA assignment |
| `[TICKET]` | Idempotent grievance ticket creation |
| `[TTS]` | Sarvam AI multilingual speech synthesis |
| `[PLAYBACK]` | ARI 8 kHz `μ-law` audio playback |
| `[SMS]` | Twilio multilingual citizen notification |
| `[NEON_DB]` | Neon PostgreSQL persistent application data |

---

## Microphone Isolation & Audio Input Pipeline

```text
CITIZEN MICROPHONE
       |
       v
DEVICE AUDIO CAPTURE ([MIC_CAPTURE])
       |
       v
MICROPHONE ISOLATION ([MIC_ISOLATION])
       |
       +-- Noise suppression ([NOISE_SUPPRESSION])
       +-- Echo cancellation ([ECHO_CANCELLATION])
       +-- Gain control
       +-- Voice activity detection ([VAD])
       |
       v
SIP / WEBRTC MEDIA ([SIP_SIGNALING] / [RTP_MEDIA])
       |
       v
ASTERISK RTP ([ASTERISK_PBX])
       |
       v
AUDIOSOCKET ([AUDIOSOCKET_RX])
       |
       v
AWAAZ AUDIO INGESTION (awaaz/sip_audiosocket_adapter.py)
       |
       v
PER-SESSION AUDIO PROCESSING
```

### Android Zoiper (`[ANDROID_ZOIPER]`)
1. Android OS grants microphone permission to Zoiper.
2. Zoiper captures audio from the selected handset/headset mic (`[MIC_CAPTURE]`).
3. SIP signaling registers endpoint `1002` over UDP `:5060` (`[SIP_SIGNALING]`).
4. RTP negotiates `ulaw`/`alaw` (8 kHz mono) and streams to Asterisk (`[RTP_MEDIA]`).
5. Asterisk bridges the caller channel with `ExternalMedia(..., encapsulation="audiosocket", fmt="slin16")` (`[ASTERISK_PBX]`).

### Browser WebRTC (`[BROWSER_PHONE]`)
1. `useWebRTCPhone.ts` explicitly calls `navigator.mediaDevices.getUserMedia({ audio: true, video: false })` (`[MIC_CAPTURE]`), surfacing permission errors if denied (`MIC: denied`).
2. Browser WebRTC applies acoustic echo cancellation, noise suppression, and automatic gain control natively in the `RTCPeerConnection` audio pipeline (`[ECHO_CANCELLATION]`, `[NOISE_SUPPRESSION]`).
3. SIP.js registers endpoint `2001` over WS/WSS (`:8088/ws` or Nginx `/asterisk-ws`) and establishes DTLS-SRTP media with ICE/STUN (`[PJSIP_ENDPOINT]`).

### Per-Session Isolation Verified in Source (`awaaz/sip_audiosocket_adapter.py`)
- **One VAD per call**: `_on_stasis_start()` creates `self._vads[session.session_id] = VADProcessor(aggressiveness=2, silence_ms=700, sample_rate=16000)`—no shared mutable VAD state across concurrent calls (`[MIC_ISOLATION]`, `[VAD]`).
- **One AudioSocket UUID & DB session per call**: Each call binds a unique `call_uuid`, `session_id`, `bridge_id`, and `database_session_id`.
- **RMS & Clipping Monitoring**: `_worker()` logs `[AUDIO_RX] [AUDIO_RX_RMS] [AUDIO_RX_ACTIVE|AUDIO_RX_SILENCE]` with `rms` and `peak` amplitude; `pcm16_to_ulaw()` clips samples to `[-32768, 32767]`.
- **Sample-Rate Normalization**: `_normalize_pcm_to_16k()` resamples 8 kHz `0x10` frames to 16 kHz mono PCM16 before VAD/Whisper.
- **Note on Server-Side Noise Suppression**: Client-side browser WebRTC provides built-in noise suppression/AEC; `awaaz/sip_audiosocket_adapter.py` relies on `VADProcessor` + RMS thresholding rather than a separate server-side RNNoise filter.

---

## Asterisk & PBX Architecture

- **Why the microphone does not connect directly to Groq**: Citizens call via SIP/WebRTC phones; Asterisk terminates SIP/RTP/DTLS-SRTP, transcodes codecs, manages call state via **ARI** (`:8088`), and streams raw PCM over **AudioSocket** (`:8090`) to `live_conversation.py`.
- **Signaling vs. Media vs. Control**:
  - `[SIP_SIGNALING]` (`5060` UDP/TCP, `8088` WS/WSS): Registration (`REGISTER`) and call setup (`INVITE`/`BYE`).
  - `[RTP_MEDIA]` (`10000-10020/udp`): Bidirectional audio packets.
  - `[ARI]` (`8088`, private): HTTP/WebSocket control (`StasisStart`, `Answer`, `Play`, `Bridges`, `ExternalMedia`).
  - `[AUDIOSOCKET_RX]` (`8090`, private): Low-latency TCP PCM16 stream between Asterisk and AWAAZ.

### Configured PJSIP Endpoints (`asterisk/pjsip.conf` & `asterisk/extensions.conf`)
- `1002`: Android Zoiper (`context = internal`, `ulaw`/`alaw`)
- `1001`: Optional MacBook/Desktop Zoiper (`context = internal`, `ulaw`/`alaw`)
- `2001`: Browser WebRTC (`context = awaaz-browser`, `webrtc = yes`, `dtls_auto_generate_cert = yes`, `ice_support = yes`, `media_encryption = dtls`, `use_avpf = yes`, `rtcp_mux = yes`, `opus`/`ulaw`/`alaw`)
- `3000`: Inbound AWAAZ AI service (`[awaaz-inbound]` → `Answer()` → `Stasis(awaaz,inbound)`)
- `2000`: Internal audio echo test (`[awaaz-echo]` → `Answer()` → `Echo()`)

### NAT Traversal Settings (`asterisk/pjsip.conf`)
Per [Asterisk PJSIP NAT Documentation](https://docs.asterisk.org/Configuration/Channel-Drivers/SIP/Configuring-res_pjsip/Configuring-res_pjsip-to-work-through-NAT/):
```ini
rtp_symmetric=yes
force_rport=yes
rewrite_contact=yes
direct_media=no
```
- `rtp_symmetric=yes`: Sends RTP back to the observed source IP:port (essential behind NAT).
- `force_rport=yes`: Replies to the source UDP port for SIP signaling.
- `rewrite_contact=yes`: Updates the Contact header with the client's reachable address.
- `direct_media=no`: Keeps Asterisk in the media path so ARI/AudioSocket always receive audio.

---

## Android Zoiper Setup (`1002`)

Installing Zoiper on your MacBook (`1001`) is **optional**; Android Zoiper (`1002`) and Browser WebRTC (`2001`) operate independently.
1. Create a SIP account in Android Zoiper:
   - **Username / Auth Username**: `1002`
   - **Password**: Value of `auth1002` in `asterisk/pjsip.conf` (keep out of Git/logs)
   - **Host / Domain**: `<MacBook-LAN-IP>:5060`
   - **Transport**: `UDP` · **Codecs**: `PCMU (ulaw)` and `PCMA (alaw)`
2. Grant Android **Microphone** permission and verify audio by dialing `2000` (Echo Test).
3. Verify registration from the host:
```bash
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"
docker exec awaaz-asterisk asterisk -rx "pjsip show endpoint 1002"
docker exec awaaz-asterisk asterisk -rx "core show channels verbose"
```

---

## Inbound & Outbound Calling Lifecycles

### Inbound Call Flow (`3000`)
```text
[ANDROID_ZOIPER] / [BROWSER_PHONE] -> [MIC_CAPTURE] -> [SIP_SIGNALING] -> [ASTERISK_PBX]
  -> [RTP_MEDIA] -> [ARI] -> [AUDIOSOCKET_RX] -> [AWAAZ ENGINE] -> [STT] -> [NLP]
  -> [DEPARTMENT_ROUTER] -> [TICKET] -> [TTS] -> [AUDIOSOCKET_TX] -> [ASTERISK_PBX] -> [CITIZEN SPEAKER]
```
1. Caller dials `3000` → `[awaaz-inbound]` answers and enters `Stasis(awaaz,inbound)`.
2. `sip_audiosocket_adapter.py` answers, binds `call_uuid`, creates an isolated `VADProcessor`, builds a `mixing` bridge, and attaches `ExternalMedia` (`audiosocket` on `:8090`).
3. On `StasisEnd`, `_cleanup_session()` destroys the bridge, closes the DB session (`[DB_COMMIT]`), and removes temporary `.ulaw` turn files.

### Outbound Call Flow (`awaaz/outbound_call.py`)
```bash
python3 awaaz/outbound_call.py \
  --ext 1002 \
  --mode grievance \
  --language auto
```
1. **Validation & ARI Auth**: Validates `--ext` (`1001`/`1002`/`1003`) or `--mobile` (E.164 + `--consent` + `OUTBOUND_SIP_TRUNK`), verifies ARI HTTP auth (`[ARI]`) and Stasis app registration.
2. **Endpoint Check & Originate**: Confirms `PJSIP/1002` is `online`, creates a `[NEON_DB]` `VoiceSession`, and originates `PJSIP/1002` → `Stasis(awaaz,outbound)`.
3. **Answer & Conversation**: Once answered, the same `live_conversation.py` STT/NLP/TTS/Ticket/SMS pipeline conducts the call.
4. **Failure Modes**: Cleanly reports HTTP `401` ARI auth failures, `offline` endpoints, missing consent/trunk, `BUSY`, and `NO_ANSWER` ring timeouts.

---

## Browser WebRTC Calling (`2001`)

`frontend/src/hooks/useWebRTCPhone.ts` and `frontend/src/pages/CitizenPortalPage.tsx` implement a real SIP.js WebRTC telephone (number input, `3000 AI` / `2000 Echo` presets, `Dial`, `Reconnect`, `MM:SS` timer, `MIC`/`AUDIO`/`WEBRTC` pills, mute/unmute, speaker playback, hangup) backed by PJSIP `[2001]` (`DTLS-SRTP`, `icesupport = yes`, STUN/WSS).

---

## Audio Format Conversion & AudioSocket Frames

See [docs/AUDIO_FORMATS.md](docs/AUDIO_FORMATS.md) and [Asterisk AudioSocket Docs](https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/).

| Frame | Meaning |
|---|---|
| `0x00` | Termination / Hangup |
| `0x01` | UUID handshake (16-byte UUID) |
| `0x10` | PCM16 mono 8 kHz (`320` bytes/frame) |
| `0x12` | PCM16 mono 16 kHz (`640` bytes/frame) |

Every frame uses a 3-byte header: `[1-byte type][2-byte big-endian uint16 length][N bytes payload]`. TTS audio from Sarvam is converted to 8 kHz mono `μ-law` (`pcm16_to_ulaw()`) for ARI playback (`[PLAYBACK]`).

---

## Conversational Intelligence, Ticket State Machine & SMS

### State Machine (`backend/app/services/voice_session_service.py`)
```text
GREETING -> COMPLAINT_CAPTURE -> INTENT_CLASSIFICATION -> CLARIFICATION
  -> DEPARTMENT_MAPPING -> CITIZEN_CONFIRMATION -> TICKET_CREATION
  -> SLA_ESTIMATION -> SMS_NOTIFICATION -> TICKET_CONFIRMATION -> SESSION_CONTINUES_OR_ENDS
```
- **Department & SLA Mapping**: Uses `DEPT_MAPPING` + `SmartRouter` (`DEPT_WATER_001` 3d, `DEPT_ELEC_001` 2d, `DEPT_SAN_001` 2d, `DEPT_ROADS_001` 7d, `DEPT_FOOD_001` 5d, `DEPT_SOC_001` 7d, `DEPT_HOUS_001` 10d, `DEPT_AGRI_001` 7d, default 5d).
- **Idempotency**: Once `submission_status == "submitted"` and `conversation_status == "registered"`, follow-up turns never re-prompt or duplicate tickets.
- **SMS Lifecycle (`backend/app/services/sms_service.py`)**: Dispatches localized Hindi/Marathi/English SMS with Ticket ID, department, summary, registration/SLA dates, and tracking info. Truthfully records `SENT` / `DELIVERED` (via Twilio webhook), `queued`, `dry_run`, `PENDING_NO_MOBILE` (when calling from SIP extension `1002` without a mobile number), or `FAILED`.

---

## Tagged Terminal Walkthrough

Start the canonical engine:
```bash
python3 -u awaaz/live_conversation.py --sip
```

*Actual startup log excerpt (`awaaz.sip_adapter` & `src.ari_client`):*
```text
2026-12-07 21:41:21,129 - awaaz.sip_adapter - INFO - [AUDIOSOCKET] Listening on 0.0.0.0:8090
2026-12-07 21:41:21,129 - src.ari_client - INFO - Connecting to ARI at 127.0.0.1:8088
2026-12-07 21:41:21,132 - awaaz.sip_adapter - INFO - SIP audio worker 0 started
2026-12-07 21:41:21,140 - src.ari_client - INFO - [ARI] HTTP authentication successful
2026-12-07 21:41:21,168 - src.ari_client - INFO - [ARI] WebSocket connected
2026-12-07 21:41:21,169 - awaaz.sip_adapter - INFO - [ARI] Application awaaz registered
2026-12-07 21:41:21,169 - awaaz.sip_adapter - INFO - [READY] AWAAZ inbound calling ready (engine=live_conversation.py, media_dir=/path/to/awaaz/media)
```

*Illustrative end-to-end call & grievance trace (mapped to component tags):*
```text
[ASTERISK_PBX] Incoming channel PJSIP/1002-00000001 -> Stasis(awaaz,inbound)
[MIC_ISOLATION] Session VADProcessor(16000Hz) and AudioSocket UUID bound
[AUDIOSOCKET_RX] [UUID_RECEIVED] uuid=7c9e6679-7425-40de-944b-e07fc1f90ae7
[AUDIO_RX] [AUDIO_RX_RMS] [AUDIO_RX_ACTIVE] rms=1420.5 peak=6812 vad_active=True
[VAD] call_id=7c9e6679 session_id=sess_9a81f2 samples=38400
[STT] [STT_DONE] [STT_TEXT] lang=en elapsed_ms=450 text="There is no water supply in Ward 8 for 3 days"
[NLP] [NLP_START] call_id=7c9e6679 session_id=sess_9a81f2
[DEPARTMENT_ROUTER] Mapped DEPT_WATER_001 (Water Supply Department, SLA=3d)
[TICKET] Created DD-WAT-2026-041920
[TTS] [TTS_START] -> [TTS_DONE] lang=en ok=True elapsed_ms=640
[AUDIOSOCKET_TX] [AUDIO_TX] -> [PLAYBACK_DONE] playback_id=...
[SMS] Status recorded: PENDING_NO_MOBILE (or Twilio SID when mobile verified)
[DB_COMMIT] Finalized session_id=sess_9a81f2 interrupted=False
```

---

## Troubleshooting & Diagnostics

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for the full 16-symptom diagnostic matrix, and use:
```bash
python3 awaaz/live_conversation.py --status
pgrep -af "live_conversation.py"
lsof -nP -iTCP:8090 -sTCP:LISTEN
docker exec awaaz-asterisk asterisk -rx "ari show apps"
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"
docker logs -f awaaz-asterisk
```

---

## Detailed Documentation

- **Architecture & Audio**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/VOICE_PIPELINE.md](docs/VOICE_PIPELINE.md) · [docs/AUDIO_FORMATS.md](docs/AUDIO_FORMATS.md) · [docs/DATABASE.md](docs/DATABASE.md)
- **Telephony & Calling**: [docs/ASTERISK_SETUP.md](docs/ASTERISK_SETUP.md) · [docs/ZOIPER_SETUP.md](docs/ZOIPER_SETUP.md) · [docs/BROWSER_WEBRTC.md](docs/BROWSER_WEBRTC.md) · [docs/INBOUND_CALLING.md](docs/INBOUND_CALLING.md) · [docs/OUTBOUND_CALLING.md](docs/OUTBOUND_CALLING.md)
- **Tickets, SMS & Auth**: [docs/TICKET_LIFECYCLE.md](docs/TICKET_LIFECYCLE.md) · [docs/SMS_NOTIFICATIONS.md](docs/SMS_NOTIFICATIONS.md) · [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md) · [docs/AUTHENTICATION_AND_RBAC.md](docs/AUTHENTICATION_AND_RBAC.md)
- **Deployment, Testing & Troubleshooting**: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/TESTING.md](docs/TESTING.md) · [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) · [infrastructure/cloud/cloudflare/README.md](infrastructure/cloud/cloudflare/README.md)
- **Git Workflow & CI/CD**: [docs/BRANCHING_STRATEGY.md](docs/BRANCHING_STRATEGY.md) · [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md) · [docs/BRANCH_PROTECTION.md](docs/BRANCH_PROTECTION.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md)
