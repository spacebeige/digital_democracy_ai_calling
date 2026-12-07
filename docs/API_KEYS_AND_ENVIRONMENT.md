# API Keys, Credentials & Environment Variables Audit

Every variable below was discovered directly in source code (`backend/`, `awaaz/`, `docker/`, and root scripts). No credentials were fabricated, and no real secrets are committed.

---

## 1. Complete Environment Variable Inventory

### A. Database & Cache Credentials
| Variable | Service | Purpose | Consumed In | Mandatory? | Stage Needed | Env |
|---|---|---|---|---|---|---|
| `DATABASE_URL` | SQLite / PostgreSQL / NeonDB | SQLAlchemy connection string (defaults to `sqlite:///./complaints.db`) | `backend/app/database.py`, `database_router.py`, `setup_database.py` | Optional locally / Mandatory for Postgres | Step 2 (DB) | Local / Prod |
| `DB_POOL_SIZE` | SQLAlchemy Postgres | Connection pool size (default `10`) | `backend/app/database.py` | Optional | Step 2 (DB) | Prod |
| `DB_MAX_OVERFLOW` | SQLAlchemy Postgres | Max overflow connections (default `20`) | `backend/app/database.py` | Optional | Step 2 (DB) | Prod |
| `DB_POOL_TIMEOUT` | SQLAlchemy Postgres | Pool checkout timeout seconds (default `30`) | `backend/app/database.py` | Optional | Step 2 (DB) | Prod |
| `NEON_DB_KEY` | NeonDB (legacy script) | Postgres connection URL for `api_grievance_multilingual.py` | `api_grievance_multilingual.py` | Optional (legacy) | Optional | Local / Prod |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL (Docker / legacy scripts) | Individual Postgres connection params | `docker/docker-compose.yml`, `setup_database.py`, `database_router.py` | Optional (if `DATABASE_URL` set) | Step 2 (Docker) | Local / Prod |
| `REDIS_HOST`, `REDIS_URL` | Redis | Cache / session store host & URL | `backend/app/config.py`, `docker/docker-compose.yml` | Optional | Step 8 (Docker) | Local / Prod |

### B. AI / LLM Provider Credentials
| Variable | Service | Purpose | Consumed In | Where to Obtain | Mandatory? | Stage Needed |
|---|---|---|---|---|---|---|
| `SARVAM_API_KEY` | Sarvam AI | Primary NLP classification, SmartRouter, STT/TTS/translation/transliteration | `backend/app/config.py`, `awaaz/src/pipeline/{stt,tts,nlp,phonetics,sentence_language_detector}.py` | [Sarvam AI Dashboard](https://dashboard.sarvam.ai/) | Optional (falls back to mock) | Step 4 (AI) |
| `SARVAM_API_ENDPOINT`, `SARVAM_TRANSLATE_API_URL`, `SARVAM_TRANSLITERATE_API_URL`, `SARVAM_LANG_DETECT_API_URL`, `SARVAM_TTS_API_URL` | Sarvam AI | Endpoint URL overrides | `backend/app/config.py`, `awaaz/src/pipeline/*` | Sarvam AI Docs | Optional (has defaults) | Step 4 (AI) |
| `SARVAM_TIMEOUT`, `SARVAM_MAX_RETRIES`, `SARVAM_ENABLE_PHONETIC` | Sarvam AI | Client timeout, retries, phonetic flag | `backend/app/config.py`, `awaaz/src/pipeline/stt.py` | Configuration | Optional | Step 4 |
| `USE_MOCK_NLP` | Internal | Force mock NLP mode (`true`/`false`) | `backend/app/config.py` | Configuration | Optional | Step 1 (Startup) |
| `GROQ_API_KEY` | Groq | Fast LLM inference (AWAAZ NLP, `analytical_model.py`, `scheme_classifier.py`) & Whisper STT | `backend/app/config.py`, `awaaz/src/pipeline/{stt,nlp,phonetics}.py`, `analytics/analytical_model.py` | [Groq Console](https://console.groq.com/keys) (free tier available) | Optional (Ollama fallback) | Step 4 (AI) |
| `GROQ_MODEL`, `GROQ_API_URL` | Groq | Model name (`llama-3.1-8b-instant`) & base URL | `.env.example`, `awaaz/src/pipeline/phonetics.py` | Groq Docs | Optional | Step 4 |
| `GROK_API_KEY` | xAI Grok | State government schemes lookup enrichment | `backend/app/services/state_schemes_service.py`, `backend/app/config.py` | [xAI Console](https://console.x.ai/) | Optional (local fallback) | Step 4 (AI) |
| `OLLAMA_URL`, `OLLAMA_MODEL` | Ollama (local) | Local LLM fallback (`http://localhost:11434/api/generate`) | `.env.example`, `awaaz/config.yaml` | Local Ollama install | Optional | Step 4 (Local) |
| `STT_API`, `TTS_API`, `LLM_API` | Local Microservices | HTTP URLs for `/calls/handle-turn` & `/complaints/` (`localhost:9000-9002`) | `backend/app/config.py` | Local / Docker | Optional (unless using `/calls/handle-turn`) | Step 5 (Voice) |

### C. Voice / STT / TTS / Language Detection
| Variable | Service | Purpose | Consumed In | Where to Obtain | Mandatory? | Stage Needed |
|---|---|---|---|---|---|---|
| `ELEVENLABS_API_KEY` | ElevenLabs | Speech-to-Text (`scribe_v1`) & TTS | `awaaz/src/pipeline/{stt,tts}.py`, `backend/app/config.py` | [ElevenLabs](https://elevenlabs.io/) | Optional | Step 5 (Voice) |
| `ELEVENLABS_STT_API_URL`, `ELEVENLABS_STT_MODEL_ID` | ElevenLabs | STT endpoint & model ID | `awaaz/src/pipeline/stt.py` | ElevenLabs Docs | Optional | Step 5 |
| `BHASHINI_API_KEY`, `BHASHINI_API_URL` | Bhashini (Govt of India) | Indian language STT fallback | `awaaz/src/pipeline/stt.py` | [Bhashini Portal](https://bhashini.gov.in/) | Optional | Step 5 (Voice) |
| `HF_API_KEY`, `HF_STT_API_URL` | HuggingFace Inference | Whisper-large-v3 STT fallback | `awaaz/src/pipeline/stt.py` | [HuggingFace Tokens](https://huggingface.co/settings/tokens) | Optional | Step 5 (Voice) |
| `GOOGLE_APPLICATION_CREDENTIALS` | Google Cloud TTS | Path to GCP service account JSON | `docker/docker-compose.yml`, `awaaz/setup_google_cloud_tts.sh` | Google Cloud Console | Optional | Step 5 (Voice) |
| `STT_PRIMARY`, `TTS_PRIMARY`, `STT_CONFIDENCE_THRESHOLD` | AWAAZ | Primary provider selection & confidence threshold | `awaaz/src/pipeline/{stt,tts}.py`, `docker/docker-compose.yml` | Configuration | Optional | Step 5 |
| `FASTTEXT_MODEL_PATH`, `MIXED_LANG_THRESHOLD`, `PURE_LANG_THRESHOLD`, `ENGLISH_HEAVY_THRESHOLD`, `ENABLE_PHONETIC_DEBUG` | FastText / AWAAZ | Local language ID model (`/tmp/lid.176.bin`) & thresholds | `awaaz/src/pipeline/lang_detect.py`, `phonetics.py` | FastText `lid.176.bin` | Optional | Step 5 |

### D. Telephony / Asterisk
| Variable | Service | Purpose | Consumed In | Mandatory? | Stage Needed |
|---|---|---|---|---|---|
| `ASTERISK_HOST`, `ASTERISK_ARI_PORT`, `ASTERISK_ARI_USERNAME`, `ASTERISK_ARI_PASSWORD` | Asterisk ARI | Telephony SIP/AudioSocket control | `awaaz/config.yaml`, `awaaz/docker-compose.yml` | Only for live SIP telephony | Step 5 (Telephony) |

### E. SMS Provider & Webhook Credentials
| Variable | Service | Purpose | Consumed In | Where to Obtain | Mandatory? | Stage Needed |
|---|---|---|---|---|---|---|
| `TWILIO_ACCOUNT_SID` | Twilio | Account identifier (`AC...`) | `backend/app/config.py`, `sms_service.py`, `sms_notifier.py` | [Twilio Console](https://console.twilio.com/) | Mandatory for live SMS | Step 6 (SMS) |
| `TWILIO_AUTH_TOKEN` | Twilio | Auth token for REST API & `X-Twilio-Signature` webhook verification | `backend/app/config.py`, `sms_service.py`, `sms_routes.py` | Twilio Console | Mandatory for live SMS & signed webhooks | Step 6 & 7 |
| `TWILIO_FROM_NUMBER` | Twilio | Sender E.164 phone number | `backend/app/config.py`, `sms_service.py` | Twilio Console (trial/paid number) | Mandatory for live SMS | Step 6 (SMS) |
| `TWILIO_PUBLIC_BASE_URL` | Public HTTPS / ngrok | Public base URL for `/public/qr/*.png` MMS media & webhooks | `backend/app/config.py`, `sms_routes.py` | ngrok / Reverse Proxy / Cloud domain | Mandatory for local-hosted MMS QR | Step 6 & 7 |
| `SMS_DEFAULT_COUNTRY_CODE` | Internal | Default country code for 10-digit numbers (default `+91`) | `backend/app/config.py`, `sms_service.py` | Configuration | Optional | Step 6 |
| `SMS_DRY_RUN` | Internal | `true` skips Twilio API calls and returns simulated payload | `backend/app/config.py`, `sms_service.py` | Configuration | Optional (recommended `true` locally) | Step 1 & 6 |
| `SMS_MMS_FALLBACK_TO_TEXT` | Internal | Retry as plain SMS if MMS fails (`true`) | `backend/app/config.py`, `sms_service.py` | Configuration | Optional | Step 6 |
| `FAST2SMS_API_KEY` | Fast2SMS | Legacy AWAAZ post-call SMS hook | `awaaz/config.yaml`, `awaaz/docker-compose.yml` | [Fast2SMS](https://www.fast2sms.com/) | Optional (AWAAZ only) | Step 6 (AWAAZ) |

### F. QR Media & AWS S3 Storage (Optional)
| Variable | Service | Purpose | Consumed In | Where to Obtain | Mandatory? | Stage Needed |
|---|---|---|---|---|---|---|
| `QR_IMAGE_DIR` | Local Filesystem | Directory for generated QR PNGs (default `backend/data/qr`) | `backend/app/config.py`, `qr_service.py`, `main.py` | Configuration | Optional | Step 6 |
| `USE_S3_FOR_QR` | AWS S3 | Upload QR PNGs to S3 instead of local `/public/qr` (`false`) | `backend/app/config.py`, `qr_service.py` | Configuration | Optional | Step 8 (Prod) |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | AWS IAM | S3 upload credentials | `backend/app/config.py`, `qr_service.py` | AWS IAM Console | Only if `USE_S3_FOR_QR=true` | Step 8 (Prod) |
| `AWS_S3_BUCKET_NAME`, `AWS_S3_REGION`, `AWS_S3_QR_PREFIX`, `AWS_S3_PUBLIC_BASE_URL` | AWS S3 | Target bucket, region (`us-east-1`), key prefix (`qr`), CDN URL | `backend/app/config.py`, `qr_service.py` | AWS S3 Console | Only if `USE_S3_FOR_QR=true` | Step 8 (Prod) |

---

## 2. Sequential API Key Setup Guide

1. **Step 1 — Application Startup:** Copy `.env.example` to `backend/.env`. Set `USE_MOCK_NLP=true` and `SMS_DRY_RUN=true`. No external keys needed to boot FastAPI and inspect `/docs` and `/health`.
2. **Step 2 — Database Connectivity:** Keep `DATABASE_URL=sqlite:///./complaints.db` for local dev, or set `DATABASE_URL=postgresql://...` (e.g., NeonDB) for PostgreSQL. Verify via `GET /db-health`.
3. **Step 3 — Authentication:** No user login/OAuth credentials are required. For Twilio webhook verification, `TWILIO_AUTH_TOKEN` acts as the HMAC-SHA1 shared secret.
4. **Step 4 — AI Functionality:** Set `SARVAM_API_KEY` (and `USE_MOCK_NLP=false`) for real SmartRouter/NLP classification, `GROQ_API_KEY` for AWAAZ/analytics LLM, and optionally `GROK_API_KEY` for live scheme enrichment.
5. **Step 5 — Voice Calling:** Set `ELEVENLABS_API_KEY` / `BHASHINI_API_KEY` / `HF_API_KEY` as needed for AWAAZ STT/TTS, `STT_API`/`LLM_API`/`TTS_API` if running separate audio microservices, and `ASTERISK_*` if connecting to Asterisk SIP.
6. **Step 6 — SMS Dispatch:** Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, and `SMS_DRY_RUN=false`. For MMS QR images without S3, set `TWILIO_PUBLIC_BASE_URL` to your public HTTPS URL (e.g., ngrok).
7. **Step 7 — Webhook Processing:** Configure Twilio status callback to `https://<host>/sms/webhook/status` and inbound SMS webhook to `https://<host>/sms/webhook/inbound` (requires `TWILIO_AUTH_TOKEN` for signature validation).
8. **Step 8 — Deployment:** Optionally enable `USE_S3_FOR_QR=true` with `AWS_*` variables for persistent QR hosting, and configure `docker/docker-compose.yml` secrets.
9. **Step 9 — Production Operation:** Use separate production Twilio/Sarvam/Groq/AWS credentials and a managed PostgreSQL `DATABASE_URL` with SSL (`?sslmode=require`). Never commit `.env` or service account JSON files.
