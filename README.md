# AWAAZ — Digital Democracy AI Calling & Citizen Grievance Platform

AWAAZ is a multilingual, voice-first civic grievance redressal and government scheme discovery platform. Citizens can speak naturally via **Android Zoiper** (`1002`), a **Browser WebRTC Dialer** (`2001`), or **Automated Outbound Callbacks**, while all channels run through a single canonical conversational AI engine (`awaaz/live_conversation.py --sip`) backed by **Asterisk 23.5 (PJSIP + ARI + AudioSocket)**, **Groq Whisper STT**, **Groq `openai/gpt-oss-20b` NLP**, **Sarvam AI TTS**, **Neon PostgreSQL**, **Twilio SMS**, and a **FastAPI + React/Vite** platform.

---

## 1. Runtime Architecture Diagram

```text
ANDROID ZOIPER / BROWSER WEBRTC
              |
              v
          ASTERISK
              |
              v
       ARI + AUDIOSOCKET
              |
              v
     AWAAZ LIVE CONVERSATION
              |
       +------+------+
       |      |      |
       v      v      v
      STT    NLP     TTS
     GROQ   GROQ   SARVAM
       |      |      |
       +------+------+
              |
              v
       ASTERISK PLAYBACK
              |
              v
       CITIZEN RECEIVES
         VOICE REPLY
              |
       +------+------+
       |             |
       v             v
    NEON DB       SMS SERVICE
       |
       v
  GRIEVANCE TICKET
```

> **Canonical Engine Rule:** `awaaz/live_conversation.py --sip` is the sole authoritative voice/STT/NLP/TTS engine. Do **not** run `awaaz/main.py` as a parallel engine or start duplicate AudioSocket adapters.

---

## 2. Canonical Startup Command & Terminal Output

Start the single-instance canonical SIP voice engine:

```bash
python3 -u awaaz/live_conversation.py --sip
```

Observed startup sequence from `awaaz/live_conversation.py --sip` (`awaaz.sip_adapter` and `src.ari_client`):

```text
2026-12-07 21:41:21,129 - awaaz.sip_adapter - INFO - [AUDIOSOCKET] Listening on 0.0.0.0:8090
2026-12-07 21:41:21,129 - src.ari_client - INFO - Connecting to ARI at 127.0.0.1:8088
2026-12-07 21:41:21,132 - awaaz.sip_adapter - INFO - SIP audio worker 0 started
2026-12-07 21:41:21,134 - awaaz.sip_adapter - INFO - SIP audio worker 1 started
2026-12-07 21:41:21,134 - awaaz.sip_adapter - INFO - SIP audio worker 2 started
2026-12-07 21:41:21,134 - awaaz.sip_adapter - INFO - SIP audio worker 3 started
2026-12-07 21:41:21,140 - src.ari_client - INFO - [ARI] HTTP authentication successful
2026-12-07 21:41:21,168 - src.ari_client - INFO - [ARI] WebSocket connected
2026-12-07 21:41:21,169 - awaaz.sip_adapter - INFO - [ARI] Application awaaz registered
2026-12-07 21:41:21,169 - awaaz.sip_adapter - INFO - [READY] AWAAZ inbound calling ready (engine=live_conversation.py, media_dir=/path/to/awaaz/media)
```

Verify health, PID lock, ARI, and AudioSocket status at any time:

```bash
python3 awaaz/live_conversation.py --status
```

```text
=== AWAAZ Canonical Voice Engine Status ===
PID                 : 91808 (RUNNING)
Process Health      : HEALTHY
ARI Connection      : HTTP 200 OK
ARI App Registered  : True
AudioSocket (:8090) : LISTENING
Active DB Sessions  : 75
Last Health Check   : 2026-12-07T16:29:55Z
```

Manage lifecycle safely with `--stop` or `--restart` (uses `SingleInstanceLock` + `.sip_adapter.state.json`).

---

## 3. Incoming Call — Live Terminal Walkthrough

When a citizen on Android Zoiper (`1002`) or Browser WebRTC (`2001`) dials `3000`, Asterisk enters `Stasis(awaaz,inbound)` and bridges `ExternalMedia` to AudioSocket `:8090`.

*Illustrative inbound call log sequence matching `awaaz/sip_audiosocket_adapter.py` and `awaaz/src/audiosocket_handler.py`:*

```text
2026-12-07 21:45:02,110 - src.audiosocket_handler - INFO - [AUDIOSOCKET_CONNECTED] [UUID_RECEIVED] uuid=7c9e6679-7425-40de-944b-e07fc1f90ae7
2026-12-07 21:45:02,145 - awaaz.sip_adapter - INFO - [TTS_START] call_id=7c9e6679 session_id=sess_9a81f2 greeting=True
2026-12-07 21:45:03,020 - awaaz.sip_adapter - INFO - [TTS_DONE] call_id=7c9e6679 session_id=sess_9a81f2 elapsed_ms=875
2026-12-07 21:45:03,025 - awaaz.sip_adapter - INFO - [AUDIO_TX] call_id=7c9e6679 session_id=sess_9a81f2 sr=8000 bytes=32000

2026-12-07 21:45:08,410 - awaaz.sip_adapter - INFO - [AUDIO_RESAMPLE] session_id=sess_9a81f2 src_sr=8000 dst_sr=16000 in_bytes=320 out_bytes=640
2026-12-07 21:45:10,890 - awaaz.sip_adapter - INFO - [VAD] call_id=7c9e6679 session_id=sess_9a81f2 samples=38400
2026-12-07 21:45:11,340 - awaaz.sip_adapter - INFO - [STT_DONE] call_id=7c9e6679 session_id=sess_9a81f2 lang=en elapsed_ms=450 text="There is no water supply in my area"
2026-12-07 21:45:11,342 - awaaz.sip_adapter - INFO - [NLP_START] call_id=7c9e6679 session_id=sess_9a81f2
2026-12-07 21:45:11,980 - awaaz.sip_adapter - INFO - [TTS_START] call_id=7c9e6679 session_id=sess_9a81f2 lang=en
2026-12-07 21:45:12,620 - awaaz.sip_adapter - INFO - [TTS_DONE] call_id=7c9e6679 session_id=sess_9a81f2 ok=True elapsed_ms=640
2026-12-07 21:45:12,625 - awaaz.sip_adapter - INFO - [TTS_FORMAT] call_id=7c9e6679 session_id=sess_9a81f2 sr=8000 channels=1 samples=44000
2026-12-07 21:45:12,630 - awaaz.sip_adapter - INFO - [AUDIO_TX] call_id=7c9e6679 session_id=sess_9a81f2 sr=8000 bytes=88000
```

**Stage breakdown:**
- `[AUDIOSOCKET_CONNECTED]`: Binds the 16-byte AudioSocket UUID to the ARI Stasis channel and NeonDB `VoiceSession`.
- `[AUDIO_RESAMPLE]` & `[VAD]`: Resamples 8 kHz `slin` frames to 16 kHz PCM16 for per-session Silero/energy VAD.
- `[STT_DONE]`: Groq Whisper transcribes the utterance and detects language.
- `[NLP_START]`: `voice_session_service` combines the current utterance with NeonDB `session_context_json` and Groq `openai/gpt-oss-20b` reasoning.
- `[TTS_START]` → `[AUDIO_TX]`: Sarvam AI synthesizes the reply, converts to 8 kHz mono μ-law/PCM16, and streams audio back to Asterisk.

---

## 4. Multiturn Session Context (Single Persistent Session)

AWAAZ retains conversation history, extracted slots, and grievance state inside **one** NeonDB `VoiceSession` (`session_id=sess_9a81f2`) across all turns:

```text
Turn 1 (Citizen): "There is no water supply in my area"
  -> AI (sess_9a81f2): "I am sorry to hear about the water supply disruption. Which ward or locality are you calling from?"
Turn 2 (Citizen): "Ward 8, Shivaji Nagar"
  -> AI (sess_9a81f2, remembers water issue): "Thank you, Ward 8, Shivaji Nagar noted. How many days has the water supply been interrupted?"
Turn 3 (Citizen): "Since three days"
  -> AI (sess_9a81f2, department=Water Supply Department): "Got it—water supply disruption in Ward 8, Shivaji Nagar for 3 days, assigned to the Water Supply Department. Shall I register your complaint ticket now?"
Turn 4 (Citizen): "Yes, please register it"
  -> AI (sess_9a81f2, ticket_created=True): Speaks Ticket ID, Water Supply Department, and estimated resolution date in the citizen's language.
```

Once registered, the state machine marks `conversation_status = "registered"` so follow-up turns never regenerate or re-prompt for the same ticket.

---

## 5. Ticket Generation & SMS Notification

When the citizen confirms submission, the backend commits the ticket and SMS delivery record in NeonDB:

*Illustrative ticket & SMS persistence flow:*

```text
[TICKET] Generating grievance ticket for session_id=sess_9a81f2
[TICKET] Ticket created: DD-WAT-2026-041920 | Department: Water Supply Department | SLA: 2026-12-10
[SMS] Preparing localized confirmation (lang=en, ticket_id=DD-WAT-2026-041920)
[SMS] Status recorded: SENT (Twilio SID: SMxxxxxxxxxxxxxxxx) | or DRY_RUN / PENDING_NO_MOBILE
[DB_COMMIT] Finalized session_id=sess_9a81f2 interrupted=False
```

**Citizen receives (spoken + SMS + Citizen Portal SMS Panel):**
- **Ticket ID** (e.g. `DD-WAT-2026-041920`)
- **Complaint Summary** & **Assigned Department** (`Water Supply Department`)
- **Registration Date** & **Estimated Resolution Date** (SLA-calculated)
- **Tracking Instructions** (via Citizen Portal)
- **Truthful SMS Status**: Distinguishes live Twilio `SENT` SIDs from `DRY_RUN` (`SMS_DRY_RUN=true`) or `PENDING_NO_MOBILE` (when calling from a local SIP extension without a verified mobile number).

---

## 6. Outbound Calling (`awaaz/outbound_call.py`)

Both inbound and outbound calls use the same `awaaz/live_conversation.py --sip` engine.

```bash
python3 awaaz/outbound_call.py \
  --ext 1002 \
  --mode grievance \
  --language auto
```

**Successful outbound flow (illustrative when Zoiper `1002` is online and answers):**

```text
[OUTBOUND] Validating destination=1002 (type=sip_extension)
[ARI] HTTP authentication successful | Stasis app 'awaaz' registered
[PJSIP] Endpoint PJSIP/1002 state=online
[OUTBOUND] Originating channel=awaaz-out-8f31c0a219 -> Stasis(awaaz,outbound) session_id=sess_7b21d9
[OUTBOUND] status=ANSWERED ok=True session_id=sess_7b21d9 channel_id=awaaz-out-8f31c0a219 call_uuid=...
```

**Observed failure examples (actual CLI output):**

```text
# Offline / unregistered SIP extension:
[OUTBOUND] status=FAILED ok=False session_id=None channel_id=None call_uuid=None
[OUTBOUND_INFO] PJSIP/1001 is 'offline' (register Zoiper before originating)

# Missing citizen consent for external mobile number:
[OUTBOUND] status=FAILED ok=False session_id=None channel_id=None call_uuid=None
[OUTBOUND_INFO] Explicit consent is required before originating an outbound call to a mobile number.

# Invalid ARI credentials:
[OUTBOUND] status=FAILED ok=False session_id=None channel_id=None call_uuid=None
[OUTBOUND_INFO] ARI authentication/connectivity failed: HTTP 401 Unauthorized (check ASTERISK_ARI_USERNAME / ASTERISK_ARI_PASSWORD)
```

---

## 7. Live Diagnostics

```bash
# Check running voice engine
pgrep -af "live_conversation.py"

# Check AudioSocket listener
lsof -nP -iTCP:8090 -sTCP:LISTEN

# Check ARI application
docker exec awaaz-asterisk asterisk -rx "ari show apps"

# Check SIP registrations
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts"

# Check active calls
docker exec awaaz-asterisk asterisk -rx "core show channels verbose"

# Check Asterisk logs
docker logs -f awaaz-asterisk
```

---

## 8. Quick Start & Repository Structure

```text
digital_democracy_ai_calling/
├── awaaz/                    # Canonical voice engine (live_conversation.py, ARI, AudioSocket, outbound CLI)
├── asterisk/                 # PJSIP, dialplan (extensions.conf), ARI, HTTP/WS, RTP configs
├── backend/                  # FastAPI API, SQLAlchemy models, services, workers, pytest suite
├── frontend/                 # React + TypeScript + Vite citizen portal & admin dashboard
├── data/citizen_knowledge/   # Grounded government scheme & department knowledge JSONs
├── infrastructure/cloud/     # Cloudflare Pages, Backend, and OCI Docker/Nginx templates
├── scripts/git/              # Branch audit, sync, pre-merge, and release-readiness automation
├── docs/                     # Detailed architecture, setup, runbooks, and release documentation
├── .github/workflows/        # Automated CI/CD checks for PRs into implementationv5 and main
├── .env.example              # Sanitized root environment template
├── CONTRIBUTING.md           # Branching and PR contribution workflow
└── CHANGELOG.md              # Release and stabilization history
```

```bash
# 1. Configure environment templates (never commit .env or .env.local)
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local

# 2. Start Asterisk + canonical voice engine
docker compose up -d asterisk
python3 -u awaaz/live_conversation.py --sip

# 3. Start Backend (:8000) and Frontend (:5173)
cd backend && pip install -r requirements.txt && uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

---

## 9. Detailed Documentation & Branching Workflow

- **Architecture & Pipeline**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/VOICE_PIPELINE.md](docs/VOICE_PIPELINE.md) · [docs/DATABASE.md](docs/DATABASE.md)
- **Telephony & Calling**: [docs/ASTERISK_SETUP.md](docs/ASTERISK_SETUP.md) · [docs/ZOIPER_SETUP.md](docs/ZOIPER_SETUP.md) · [docs/BROWSER_WEBRTC.md](docs/BROWSER_WEBRTC.md) · [docs/INBOUND_CALLING.md](docs/INBOUND_CALLING.md) · [docs/OUTBOUND_CALLING.md](docs/OUTBOUND_CALLING.md)
- **SMS, Auth & Config**: [docs/SMS_NOTIFICATIONS.md](docs/SMS_NOTIFICATIONS.md) · [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md) · [docs/AUTHENTICATION_AND_RBAC.md](docs/AUTHENTICATION_AND_RBAC.md)
- **Deployment & Testing**: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/TESTING.md](docs/TESTING.md) · [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) · [infrastructure/cloud/cloudflare/README.md](infrastructure/cloud/cloudflare/README.md)
- **Git Workflow & CI/CD**: [docs/BRANCHING_STRATEGY.md](docs/BRANCHING_STRATEGY.md) · [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md) · [docs/BRANCH_PROTECTION.md](docs/BRANCH_PROTECTION.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md)
