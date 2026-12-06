# Unified Integration Architecture (`implementationv5`)

## 1. High-Level Architecture

`implementationv5` unifies the **AI Voice Calling Pipeline** (`implementationv4`) and the **SMS + QR Ticket Dispatch & Managed Postgres Backend** (`implementationv4_sms`) into a single cohesive platform:

```mermaid
flowchart LR
    Caller["Citizen (Phone / SIP / Audio)"] --> Asterisk["Asterisk SIP & AudioSocket"]
    Asterisk --> Awaaz["AWAAZ Real-Time Engine (VAD / STT / NLP / TTS)"]
    Caller --> FastAPI["Unified FastAPI Backend (port 8000)"]
    Awaaz --> FastAPI
    FastAPI --> VoiceRoutes["/calls/* & /v1/router/* & /api/v1/analysis/*"]
    FastAPI --> GrievanceRoutes["/api/v1/enhanced/* & /complaints/*"]
    FastAPI --> SMSRoutes["/sms/send-ticket & /sms/webhook/*"]
    GrievanceRoutes --> DB["SQLAlchemy (SQLite / PostgreSQL / NeonDB)"]
    SMSRoutes --> Twilio["Twilio SMS/MMS API"]
    SMSRoutes --> QR["QR Generator (Local /public/qr or AWS S3)"]
```

---

## 2. Core Subsystems

### A. AI Voice Calling (`awaaz/`, `asterisk/`, `backend/app/routes/call_routes.py`, `router_routes.py`, `analysis_routes.py`)
- **Telephony:** Asterisk (`asterisk/sip.conf`, `extensions.conf`) + `awaaz/main.py` ARI & AudioSocket server (`port 8090`), plus GSM recording conversion (`asterisk/convert_audio.py`).
- **Voice Processing:** WebRTC VAD, barge-in gating, multilingual STT (Sarvam / ElevenLabs / Groq / Bhashini / HF / local Whisper), FastText + sentence-level language detection, phonetic normalization, and TTS (Sarvam / ElevenLabs / Coqui / gTTS).
- **Backend Voice APIs:**
  - `/calls/handle-turn` — Turn-based STT → LLM → TTS + DB persistence.
  - `/v1/router/route-call` & `/batch` — Layer 3 `SmartRouter` with emergency bypass, vulgarity/silence detection, and department routing.
  - `/api/v1/analysis/analyze-call` & `/batch-analyze` — Post-call transcript analysis.

### B. SMS & QR Communication (`backend/app/routes/sms_routes.py`, `sms_service.py`, `qr_service.py`)
- **Outbound Ticket SMS/MMS:** `POST /sms/send-ticket` normalizes E.164 phone numbers (default `+91`), formats ticket metadata, optionally generates a QR PNG (`qrcode` + `Pillow`) stored locally (`/public/qr/...`) or uploaded to AWS S3, dispatches via Twilio with automatic MMS-to-text fallback, and supports `dry_run=true` / `SMS_DRY_RUN=true`.
- **Inbound & Status Webhooks:** `POST /sms/webhook/status` and `POST /sms/webhook/inbound` with HMAC-SHA1 `X-Twilio-Signature` verification when `TWILIO_AUTH_TOKEN` is configured.
- **Legacy / Awaaz Hooks:** Root `sms_notifier.py` and `awaaz/src/hooks/post_call.py` (Fast2SMS) remain intact for standalone CLI/Awaaz workflows.

### C. Shared Application Services (`backend/app/config.py`, `database.py`, `middleware/db_middleware.py`)
- Unified `.env` loading (`backend/.env` primary, workspace `.env` fallback).
- Non-secret capability readiness reporting via `get_integration_status()` on `GET /` and `GET /health`.
- Per-request SQLAlchemy session management (`DatabaseSessionMiddleware`) supporting both SQLite and PostgreSQL/NeonDB.
