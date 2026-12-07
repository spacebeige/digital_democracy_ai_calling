# Credential Setup Checklist (`implementationv5`)

Verified against source code in `backend/app/config.py`, `backend/app/database.py`, `backend/app/services/`, `awaaz/`, and `docker/docker-compose.yml`. See [API_KEYS_AND_ENVIRONMENT.md](API_KEYS_AND_ENVIRONMENT.md) for the full variable-by-variable reference.

---

## 1. Local Development (Zero-Credential Mock Mode)
- [ ] Copy `.env.example` → `backend/.env` (loaded with `override=True` in `backend/app/config.py`).
- [ ] Set `DATABASE_URL=sqlite:///./complaints.db` (default).
- [ ] Set `USE_MOCK_NLP=true` and `SMS_DRY_RUN=true`.
- [ ] Start server: `cd backend && uvicorn app.main:app --reload --port 8000`.
- [ ] Confirm `GET /health` returns `"status": "ok"` and `"database": "connected"`.

---

## 2. Database (PostgreSQL / NeonDB)
- [ ] **Variable:** `DATABASE_URL` (`backend/app/database.py`)
- [ ] **Where to obtain:** [Neon Console](https://console.neon.tech/) or managed PostgreSQL provider.
- [ ] **Billing / Verification:** Free tier available on Neon; requires `?sslmode=require`.
- [ ] **Needed for:** Optional locally (SQLite default); **Required** in production.
- [ ] **Verify:** `GET /db-health` returns `{"status": "ok"}`.

---

## 3. AI / LLM Providers
- [ ] **Sarvam AI (`SARVAM_API_KEY`):**
  - **Consumer:** `backend/app/config.py` → `router_routes.py`, `smart_router.py`, `nlp_classifier.py`, `awaaz/src/pipeline/{stt,tts,nlp,phonetics,sentence_language_detector}.py`.
  - **Where to obtain:** [Sarvam AI Dashboard](https://dashboard.sarvam.ai/) (account + API key; paid/credit-based).
  - **Local / Prod:** Optional locally (`USE_MOCK_NLP=true`); **Required** for production multilingual NLP/routing/TTS.
- [ ] **Groq (`GROQ_API_KEY`):**
  - **Consumer:** `awaaz/src/pipeline/{stt,nlp,phonetics}.py`, `analytics/analytical_model.py`, `scheme_classifier.py`, `interactive_voice_to_layer3_integrated.py`.
  - **Where to obtain:** [Groq Console](https://console.groq.com/keys) (free tier available).
  - **Local / Prod:** Optional if using Ollama locally; **Required** for AWAAZ/analytics Groq inference.
- [ ] **xAI Grok (`GROK_API_KEY`):**
  - **Consumer:** `backend/app/services/state_schemes_service.py` (when `enable_grok=True`).
  - **Where to obtain:** [xAI Console](https://console.x.ai/) (billing required).
  - **Local / Prod:** Optional (falls back to local scheme database).
- [ ] **ElevenLabs (`ELEVENLABS_API_KEY`):**
  - **Consumer:** `awaaz/src/pipeline/{stt,tts}.py`.
  - **Where to obtain:** [ElevenLabs](https://elevenlabs.io/) (free tier / paid plans).
  - **Local / Prod:** Optional (fallback STT/TTS chain uses Groq/Sarvam/gTTS).

---

## 4. SMS, MMS, QR & Webhooks (Twilio + Optional AWS S3)
- [ ] **Twilio (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`):**
  - **Consumer:** `backend/app/config.py` → `sms_service.py` (`send_ticket_sms`, `validate_twilio_signature`), `sms_routes.py`, `sms_notifier.py`.
  - **Where to obtain:** [Twilio Console](https://console.twilio.com/).
  - **Billing / Verification:** Trial account works for verified recipient numbers; **paid upgrade + number/sender verification (and DLT/10DLC registration for India/US)** required for production SMS/MMS.
  - **Webhooks & Public URL:**
    - `TWILIO_PUBLIC_BASE_URL` (e.g., `https://<domain>` or ngrok HTTPS URL for local testing) is **required** when `include_qr_image=true` and `USE_S3_FOR_QR=false` so Twilio can fetch `/public/qr/<file>.png`.
    - Configure Twilio Status Callback → `POST https://<domain>/sms/webhook/status`.
    - Configure Twilio Inbound SMS → `POST https://<domain>/sms/webhook/inbound`.
    - `TWILIO_AUTH_TOKEN` is **required** for `X-Twilio-Signature` HMAC-SHA1 verification.
- [ ] **AWS S3 (`USE_S3_FOR_QR=true`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME`, `AWS_S3_REGION`):**
  - **Consumer:** `backend/app/services/qr_service.py` (`_upload_qr_to_s3`).
  - **Where to obtain:** AWS IAM + S3 Console (AWS account with billing required; bucket must allow `public-read` ACL or be fronted by `AWS_S3_PUBLIC_BASE_URL`).
  - **Local / Prod:** Optional locally (local `/public/qr` static mount used by default); **Recommended** in multi-instance/ephemeral production.

---

## 5. Telephony (Asterisk)
- [ ] **Variables:** `ASTERISK_HOST`, `ASTERISK_ARI_PORT`, `ASTERISK_ARI_USERNAME`, `ASTERISK_ARI_PASSWORD` (`awaaz/config.yaml`, `awaaz/docker-compose.yml`).
- [ ] **Where to obtain:** Local/VPS Asterisk server (`asterisk/sip.conf`, `asterisk/extensions.conf`).
- [ ] **Local / Prod:** Not needed for FastAPI HTTP API; **Required** for live SIP phone calls.
