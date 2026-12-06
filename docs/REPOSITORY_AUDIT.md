# Repository Audit — Digital Democracy AI Calling & SMS Platform

**Audit Date:** 2026-12-07  
**Repository:** `https://github.com/spacebeige/digital_democracy_ai_calling`  
**Audited Branches:** `origin/implementationv4` (`839f202205b61f756d38c7c42856b0bbaa43d654`) & `origin/implementationv4_sms` (`e21b9f83af9084f4282a57686ad0142223956586`)  
**Common Ancestor:** `ee7ec124a9adbb4b1e00e47ecb3dbdd2282df8a6` (`major implementation`)

---

## 1. Current Repository Structure

The repository is a Python-based **Citizen Grievance Redressal, AI Voice Calling, and SMS Notification Platform** ("Digital Democracy AI / Ritu / AWAAZ"). There is **no separate JavaScript/React/HTML frontend** in either branch; the user-facing API interface is served via FastAPI's OpenAPI/Swagger UI (`/docs`, `/redoc`) alongside interactive voice CLI scripts and Asterisk telephony integration.

Key top-level directories:
- `backend/` — FastAPI application (`app/main.py`), SQLAlchemy ORM (`app/models.py`, `app/database.py`), REST routes (`app/routes/`), NLP/Routing/Summary/SMS/QR services (`app/services/`), middleware (`app/middleware/`), and unit/integration tests (`app/services/tests/`, `tests/`).
- `awaaz/` — Real-time telephony & multilingual voice engine (Asterisk ARI client, AudioSocket TCP handler, WebRTC VAD, barge-in gate, STT/TTS/NLP/phonetic pipeline, `awaaz/api_server.py`, `awaaz/awaaz_recorder.py`).
- `asterisk/` *(added in `implementationv4`)* — Asterisk SIP (`sip.conf`), dialplan (`extensions.conf`), GSM-to-WAV converter (`convert_audio.py`, `convert_recordings.sh`), and systemd unit (`asterisk-converter.service`).
- `ai-services/` — Standalone LLM (`sarvam_client.py`), Whisper STT (`whisper_server.py`), and Coqui TTS (`coqui_tts.py`) service modules.
- `analytics/` — `analytical_model.py` (Groq-backed emotion & urgency analytics).
- `core/`, `routing/`, `rag-engine/`, `external_services/`, `models/`, `api_endpoints/` — Supporting grievance models, escalation engine, FAISS RAG knowledge base, and government helpline mappings.
- `docker/` & `Dockerfile` — Containerization and multi-service orchestration (`docker/docker-compose.yml`, `awaaz/docker-compose.yml`).
- Root scripts — `interactive_voice_to_layer3_integrated.py`, `sms_notifier.py`, `database_router.py`, `setup_database.py`, `migrate_database.py`, `scheme_classifier.py`, and various verification/test scripts.

---

## 2. Architecture of `implementationv4`

`implementationv4` builds on `ee7ec12` by finalizing the **Asterisk + AWAAZ multilingual voice pipeline**:
- Adds `asterisk/` configuration (`sip.conf`, `extensions.conf`) and automated `.gsm` recording conversion (`convert_audio.py`, `asterisk-converter.service`).
- Adds `awaaz/__init__.py` package wrapper and refines `awaaz/awaaz_recorder.py` (`MIN_SPEECH_SECS = 0.1`), `awaaz/src/pipeline/stt.py` (native-script Groq Whisper prompt and explicit Sarvam → ElevenLabs → Groq priority chain), and `awaaz/src/pipeline/tts.py`.
- Enhances `interactive_voice_to_layer3_integrated.py` with cross-platform audio playback (`sounddevice` → OS fallback), `tempfile.gettempdir()` instead of hardcoded `/tmp`, 2000 ms silence cutoff, and stricter scheme-naming LLM instructions.
- Pinned `backend/requirements.txt` via a full `pip freeze` (`#Oomkar req`, 164 lines).

## 3. Architecture of `implementationv4_sms`

`implementationv4_sms` builds on the exact same base `ee7ec12` by adding **production Twilio SMS/MMS + QR Ticket Dispatch + Managed Postgres/NeonDB support** to `backend/`:
- Adds `POST /sms/send-ticket` (`backend/app/routes/sms_routes.py`), `sms_service.py` (E.164 phone normalization, dry-run mode, Twilio SMS/MMS with automatic text fallback, structured ticket metadata), and `qr_service.py` (QR PNG generation via `qrcode`/`Pillow` and optional AWS S3 upload via `boto3`, plus local `/public/qr` static serving).
- Upgrades `backend/app/database.py` to support both SQLite (`complaints.db`) and PostgreSQL/NeonDB (`DATABASE_URL` with `pool_pre_ping`, `pool_recycle`, `pool_size`, `max_overflow`, `pool_timeout`, and `verify_database_connection()`).
- Adds `DatabaseSessionMiddleware` (`backend/app/middleware/db_middleware.py`) and `GET /db-health`.
- Fixes `backend.app.*` → `app.*` imports in `enhanced_grievance_routes.py` and `enhanced_grievance_routes_db.py`.
- Appends `twilio>=8.10`, `qrcode>=7.4.2`, `pillow>=10.0.0`, `psycopg[binary]`, `boto3>=1.34` to `backend/requirements.txt`.

---

## 4. Feature Comparison Matrix

| Feature | `implementationv4` | `implementationv4_sms` | Final Decision (`implementationv5`) |
|---|---|---|---|
| **AI Calling & Voice** | Asterisk SIP/dialplan, AWAAZ ARI/AudioSocket, STT/TTS/VAD, cross-platform interactive voice CLI | Inherited from `ee7ec12` (lacks `asterisk/` and `awaaz/` STT/TTS/CLI fixes) | **Preserve & integrate** `implementationv4` voice/Asterisk enhancements |
| **SMS & QR Notifications** | Root `sms_notifier.py` standalone script + `awaaz` Fast2SMS hook only | Full FastAPI `/sms/send-ticket`, `sms_service.py`, `qr_service.py` (Twilio + S3/static `/public/qr`) | **Preserve & integrate** `implementationv4_sms` + add `/sms/health` & signed webhooks |
| **Authentication** | None (no user login/JWT/OAuth in codebase) | None (no user login/JWT/OAuth; Twilio API key auth for outbound SMS) | **Document accurately**; add HMAC-SHA1 `X-Twilio-Signature` validation on SMS webhooks |
| **Database** | SQLite `complaints.db` (`backend/app/database.py`), `awaaz.db`, root Postgres scripts | SQLite + PostgreSQL/NeonDB pooling (`DATABASE_URL`), `DatabaseSessionMiddleware`, `/db-health` | **Adopt `implementationv4_sms`** `database.py` & middleware; document 3-tier schema |
| **Contacts / Citizens** | `awaaz.db` `citizens` table (hashed phone); `Complaint.phone_number` in `backend` | Same (`Complaint.phone_number` + SMS E.164 normalization) | **Unify** on `Complaint` + `awaaz.db` `citizens` without breaking either |
| **Campaigns** | Not implemented (inbound citizen grievance system) | Not implemented (inbound grievance + per-ticket SMS) | **N/A** (document as not part of either branch) |
| **Analytics** | `analytics/analytical_model.py` + `enhanced_grievance_routes_db.py` `/analytics/summary` | Same + `db_middleware` | **Preserve** unified analytics endpoints |
| **Frontend / UI** | None (FastAPI Swagger `/docs` & `/redoc` + CLI) | None (FastAPI Swagger `/docs` + `/public/qr` static mount) | **Consolidate** FastAPI OpenAPI docs & `/health` integration status |
| **APIs** | `/`, `/complaints/`, `/calls/*`, `/v1/router/*`, `/api/v1/analysis/*`, `/api/v1/enhanced/*` | Same + `/db-health`, `/sms/send-ticket`, `/public/qr` | **Reconcile** all routes; fix `/process-complaint` shadowing & `router_routes` bug |
| **Configuration** | `.env.example`, `backend/app/config.py`, `awaaz/config.yaml` | `backend/.env` priority + workspace `.env` fallback + Twilio/S3/DB vars | **Consolidate** into unified `.env.example`, `backend/app/config.py`, and Docker files |

---

## 5. Technologies & External Services

- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, Starlette middleware.
- **Database & Cache:** SQLAlchemy 2.0, SQLite (`complaints.db`, `awaaz.db`), PostgreSQL / NeonDB (`psycopg[binary]`), Redis, FAISS.
- **AI / LLM:** Sarvam AI (`SARVAM_API_KEY`), Groq (`GROQ_API_KEY`), xAI Grok (`GROK_API_KEY`), Ollama (local), HuggingFace Transformers / PyTorch / scikit-learn.
- **Voice / Telephony:** Asterisk (SIP/ARI/AudioSocket), ElevenLabs (`ELEVENLABS_API_KEY`), Bhashini (`BHASHINI_API_KEY`), HuggingFace Inference (`HF_API_KEY`), Google Cloud TTS, `faster-whisper`, `gTTS`, WebRTC VAD.
- **SMS & Storage:** Twilio (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`), Fast2SMS (`FAST2SMS_API_KEY`), `qrcode`, Pillow, AWS S3 (`boto3`).

---

## 6. Known Bugs & Incomplete Functionality Discovered

1. **Route Shadowing (`backend/app/main.py`):** `enhanced_router` and `enhanced_db_router` both registered `POST /api/v1/enhanced/process-complaint`. Because `enhanced_router` was included first, the DB-backed handler was shadowed. *(Fixed in `implementationv5` by registering `enhanced_db_router` first.)*
2. **Broken Health Endpoint (`backend/app/routes/router_routes.py:194`):** Referenced `smart_router._use_mock`, which does not exist on `SmartRouter` (`AttributeError`). *(Fixed in `implementationv5`.)*
3. **Eager Cloud SDK Imports (`qr_service.py`, `sms_service.py`):** Top-level `import boto3` and `from twilio.rest import Client` prevented FastAPI startup when those optional SDKs were absent, even in `SMS_DRY_RUN=true` or `USE_S3_FOR_QR=false` mode. *(Fixed in `implementationv5` via lazy imports.)*
4. **Docker Configuration Mismatches:**
   - `Dockerfile` ran `uvicorn backend.app.main:app` from `/app`, conflicting with `from app.*` imports inside `backend/app/`. *(Fixed in `implementationv5`.)*
   - `docker/docker-compose.yml` had mismatched default Postgres passwords (`meera123` vs `ritu123`). *(Fixed in `implementationv5`.)*
5. **Pre-existing Service Test Drift (`backend/app/services/tests/`):**
   - `test_smart_router.py`: 6 tests fail against current `SmartRouter` (expects legacy `STAGE_A` log format, `DISCONNECT` instead of `REPROMPT_USER`, and `transformer` triggers `emergency_keywords.json`).
   - `test_post_call_analyzer.py`: 3 tests fail due to `"water leak"` + `"immediately"` triggering emergency keywords, `ESCALATE_EMERGENCY` vs `TRANSFER_TO_HUMAN` mismatch, and missing `transcript_segments` field on `PostCallAnalysisOutput`.
6. **No Authentication / RBAC / Campaign / Contact CRM:** Neither branch implements user login, JWT/OAuth, or outbound campaign management.
