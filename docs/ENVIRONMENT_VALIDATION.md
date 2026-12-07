# Environment Validation Report (Sanitized)

**Branch:** `implementationv5`  
**Audit Date:** 2026-12-07  
**Env Files:** Root `.env` (`PRESENT`, loaded by `backend/app/config.py` and `database.py` via `WORKSPACE_DIR / ".env"`); `backend/.env` (`NOT PRESENT`).  
*No secret values, API keys, passwords, or connection strings are printed in this report.*

---

## 1. Credential & Configuration Readiness

| Variable | Status | Consumer | Notes |
|---|---|---|---|
| `DATABASE_URL` | **SET** | `backend/app/database.py` | Scheme `postgresql`, NeonDB (`neon=True`) |
| `NEON_DB_KEY` | **SET** | `api_grievance_multilingual.py` (legacy) | Optional when `DATABASE_URL` is set |
| `DB_PASSWORD` | **SET** | `docker/docker-compose.yml`, legacy scripts | Present |
| `JWT_SECRET_KEY` | **SET** | `backend/app/config.py` / `security.py` | Used for HS256 JWT signing |
| `ADMIN_BOOTSTRAP_SECRET` | **SET** | `backend/app/routes/auth_routes.py` | Protects `POST /auth/bootstrap` |
| `SARVAM_API_KEY` | **SET** | `backend/app/config.py`, `nlp_classifier.py`, `smart_router.py`, `awaaz/` | Validated live (`sarvam-105b`) |
| `GROQ_API_KEY` | **SET** | `backend/app/config.py`, `awaaz/`, `analytics/` | Validated live (`openai/gpt-oss-20b`) |
| `GROQ_MODEL` | **SET** | `awaaz/config.yaml`, `nlp.py`, `analytical_model.py`, `scheme_classifier.py`, `interactive_voice_to_layer3_integrated.py` | `openai/gpt-oss-20b` |
| `GROK_API_KEY` | **SET** | `backend/app/services/state_schemes_service.py` | **INVALID KEY** (live API returned HTTP 400 `Incorrect API key provided`) |
| `ELEVENLABS_API_KEY` | **MISSING** | `awaaz/src/pipeline/{stt,tts}.py` | Optional |
| `BHASHINI_API_KEY` | **MISSING** | `awaaz/src/pipeline/stt.py` | Optional |
| `HF_API_KEY` | **MISSING** | `awaaz/src/pipeline/stt.py` | Optional |
| `GOOGLE_APPLICATION_CREDENTIALS` | **MISSING** | `docker/docker-compose.yml` | Optional |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | **MISSING** | `backend/app/services/sms_service.py`, `sms_routes.py` | `SMS_DRY_RUN=true` active |
| `FAST2SMS_API_KEY` | **MISSING** | `awaaz/config.yaml` | Optional |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME` | **MISSING** | `backend/app/services/qr_service.py` | `USE_S3_FOR_QR=false` (local `/public/qr` active) |
| `ASTERISK_ARI_PASSWORD` | **MISSING** | `awaaz/config.yaml` | `asterisk` binary not installed locally |
| `REDIS_URL` | **SET** | `docker/docker-compose.yml` | Local Redis not running (`ConnectionError`) |
| `RATE_LIMIT_REDIS_URL` | **MISSING** | `backend/app/security.py` | Using local in-memory sliding-window limiter |
| `ENVIRONMENT` | **SET** (`development`) | `backend/app/config.py` | `EXPOSE_DOCS=true`, `USE_MOCK_NLP=true`, `SMS_DRY_RUN=true` |
