# AWAAZ — Digital Democracy AI Calling & Citizen Grievance Platform

AWAAZ is a multilingual, voice-first civic grievance redressal and government scheme discovery platform. Citizens can speak naturally via **Android Zoiper** (`1002`), a **Browser WebRTC Dialer** (`2001`), or **Automated Outbound Callbacks**, while all channels run through a single canonical conversational AI engine (`awaaz/live_conversation.py --sip`) backed by **Asterisk 23.5 (PJSIP + ARI + AudioSocket)**, **Groq Whisper STT**, **Groq `openai/gpt-oss-20b` NLP**, **Sarvam AI TTS**, **Neon PostgreSQL**, **Twilio SMS**, and a **FastAPI + React/Vite** platform.

---

## 1. Architecture Overview

```text
Citizen (Android Zoiper 1002 / Browser SIP.js 2001)
   │  SIP/RTP (UDP 5060, 10000-10020) or WSS (:8088/ws)
   ▼
Asterisk 23.5 (PJSIP + ARI Stasis app: "awaaz")
   │  ARI WebSocket/HTTP (:8088, private) + AudioSocket TCP (:8090, private)
   ▼
awaaz/live_conversation.py --sip  (Single Canonical Voice Engine)
   ├── Per-call VAD + 8kHz <-> 16kHz PCM16 / μ-law resampling
   ├── Groq Whisper STT  ──►  Groq openai/gpt-oss-20b NLP  ──►  Sarvam AI TTS
   └── NeonDB PostgreSQL (VoiceSessions, Grievances, Tickets, Callbacks, SMS, Audit)
   ▲
   │  REST + JWT/RBAC + Google OAuth + WebRTC Config
FastAPI Backend (:8000) ◄──► React + Vite Portal (:5173 / Vercel / Cloudflare Pages)
```

> **Canonical Engine Rule:** `awaaz/live_conversation.py --sip` is the sole authoritative voice/STT/NLP/TTS engine. Do **not** run `awaaz/main.py` as a parallel engine or start duplicate AudioSocket adapters.

---

## 2. Main Capabilities & Technology Stack

- **Telephony & Voice**: Asterisk 23.5.0 (PJSIP, ARI, AudioSocket), SIP.js WebRTC (`2001`), Android/Desktop Zoiper (`1002`/`1001`), Echo test (`2000`), AI service (`3000`).
- **AI Pipeline**: Groq Whisper STT, Groq `openai/gpt-oss-20b` conversational reasoning, Sarvam AI multilingual TTS (Hindi, Marathi, English, Hinglish).
- **Backend (`backend/`)**: FastAPI, SQLAlchemy, Pydantic, JWT + RBAC (`CITIZEN`, `OPERATOR`, `DEPARTMENT_OFFICER`, `ANALYST`, `ADMIN`), Google OAuth ID-token verification, rate limiting, idempotent callbacks, Twilio SMS/MMS dispatch.
- **Database**: Neon PostgreSQL (production) / SQLite (local/CI tests).
- **Frontend (`frontend/`)**: React 19, TypeScript, Vite, Tailwind CSS, SIP.js WebRTC dialer, Moneo-inspired Light/Dark UI (`Manrope` + `Instrument Serif`).

---

## 3. Repository Structure

```text
digital_democracy_ai_calling/
├── awaaz/                    # Canonical voice engine (live_conversation.py, ARI, AudioSocket, outbound CLI)
├── asterisk/                 # PJSIP, dialplan (extensions.conf), ARI, HTTP/WS, RTP configs
├── backend/                  # FastAPI API, SQLAlchemy models, services, workers, pytest suite
├── frontend/                 # React + TypeScript + Vite citizen portal & admin dashboard
├── data/citizen_knowledge/   # Grounded government scheme & department knowledge JSONs
├── infrastructure/cloud/     # Cloudflare Pages, Vercel/Backend, and OCI Docker/Nginx templates
├── scripts/git/              # Branch audit, sync, pre-merge, and release-readiness automation
├── docs/                     # Detailed architecture, setup, runbooks, and release documentation
├── .github/workflows/        # Automated CI/CD checks for PRs into implementationv5 and main
├── .env.example              # Sanitized root environment template
├── CONTRIBUTING.md           # Branching and PR contribution workflow
└── CHANGELOG.md              # Release and stabilization history
```

---

## 4. Quick Start (Local Development)

### Prerequisites
- Python 3.11+, Node.js 20+, Docker & Docker Compose (for local Asterisk 23.5).

### 1) Environment Configuration
```bash
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
```
Fill in `.env` (`DATABASE_URL`, `GROQ_API_KEY`, `SARVAM_API_KEY`, `JWT_SECRET_KEY`, `ASTERISK_ARI_PASSWORD`, optional `TWILIO_*`, `GOOGLE_CLIENT_ID`). **Never commit `.env` or `.env.local`.**

### 2) Database Setup
- **NeonDB**: Set `DATABASE_URL=postgresql://...?sslmode=require` in `.env`.
- **Local Dev / CI**: Defaults to `sqlite:///./complaints.db`. Tables and additive columns initialize automatically on FastAPI startup (`Base.metadata.create_all`).

### 3) Start Asterisk & Canonical Voice Engine
```bash
docker compose up -d asterisk   # or start awaaz-asterisk container
python3 -u awaaz/live_conversation.py --sip
python3 awaaz/live_conversation.py --status
```
Manage the single-instance SIP engine with `--status`, `--stop`, or `--restart`.

### 4) Start Backend & Frontend
```bash
# Terminal 1 — Backend (:8000)
cd backend && pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend (:5173)
cd frontend && npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Open `http://127.0.0.1:5173`. Citizens can self-register (`POST /auth/register`) or sign in with Google; administrators use **Bootstrap Admin** on first setup.

---

## 5. Calling & Feature Guides

- **Inbound Calling (`3000`)**: Zoiper (`1002`) or Browser WebRTC (`2001`) dials `3000` → `[awaaz-inbound]` answers → `Stasis(awaaz,inbound)` → AudioSocket `:8090` → `live_conversation.py`. See [docs/INBOUND_CALLING.md](docs/INBOUND_CALLING.md) & [docs/ZOIPER_SETUP.md](docs/ZOIPER_SETUP.md).
- **Browser WebRTC (`2001`)**: Uses `frontend/src/hooks/useWebRTCPhone.ts` + Asterisk `webrtc = yes` + `icesupport = yes`. See [docs/BROWSER_WEBRTC.md](docs/BROWSER_WEBRTC.md).
- **Outbound Calling**: Run `python3 awaaz/outbound_call.py --ext 1002 --mode grievance --language auto` or request a callback via `POST /api/v1/callbacks`. Real mobile numbers require `OUTBOUND_SIP_TRUNK` (or `TWILIO_VOICE_ENABLED=true`) and explicit consent. See [docs/OUTBOUND_CALLING.md](docs/OUTBOUND_CALLING.md).
- **Ticket & SMS Workflow**: Single idempotent ticket per confirmed grievance; localized voice announcement + Twilio SMS (or truthful `PENDING_NO_MOBILE` / `dry_run` status). See [docs/SMS_NOTIFICATIONS.md](docs/SMS_NOTIFICATIONS.md).

---

## 6. Cloud Deployment Architecture

- **Frontend**: **Vercel** or **Cloudflare Pages** (`frontend/`, `npm run build` → `dist/`, SPA fallback via `frontend/public/_redirects`).
- **Database**: **Neon PostgreSQL** (`sslmode=require`).
- **Backend**: Persistent Python host (**Render / Fly.io / VM**) running FastAPI (`uvicorn app.main:app`).
- **Telephony**: Persistent compute (VM/Docker host) for **Asterisk + `awaaz/live_conversation.py --sip`** with UDP `5060` and RTP `10000-10020` reachable. *Serverless/edge platforms (Vercel Functions, Cloudflare Workers) cannot host Asterisk UDP/RTP or persistent AudioSocket TCP listeners.*

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [infrastructure/cloud/](infrastructure/cloud/cloudflare/README.md).

---

## 7. Testing & Verification

```bash
# Voice / AudioSocket / Outbound guards
python3 -m pytest awaaz/tests/test_playback_and_audiosocket.py -v

# Backend API, RBAC, Voice Sessions, Callbacks, SMS
cd backend && python3 -m pytest tests/test_voip_call_routes.py tests/test_voice_sessions.py -v

# Frontend TypeScript & Vite production build
cd frontend && npm run build
```
See [docs/TESTING.md](docs/TESTING.md) for unit vs. integration vs. live physical test status.

---

## 8. Branching & Release Workflow

- `main`: Stable production releases only (protected, PR-only).
- `implementationv5`: Long-lived integration/staging branch.
- `feature/*` / `fix/*`: Branched from `implementationv5` and merged back via PR.

Use `./scripts/git/audit_branches.sh` and `./scripts/git/pre_merge_check.sh` before opening PRs. See [docs/BRANCHING_STRATEGY.md](docs/BRANCHING_STRATEGY.md), [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md), and [CONTRIBUTING.md](CONTRIBUTING.md).
