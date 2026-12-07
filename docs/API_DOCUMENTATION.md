# API Documentation (`implementationv5`)

Base URL (local): `http://localhost:8000`  
Interactive OpenAPI Docs: `GET /docs` (Swagger UI) and `GET /redoc`

> **Authentication Note:** The FastAPI grievance/voice/SMS endpoints do not currently enforce user JWT/OAuth login. Outbound external calls authenticate to providers via server-side environment variables, and Twilio webhooks (`/sms/webhook/*`) validate `X-Twilio-Signature` using `TWILIO_AUTH_TOKEN` when configured.

---

## 1. System & Health Endpoints

| Method | Endpoint | Purpose | Auth | Required Env Vars |
|---|---|---|---|---|
| `GET` | `/` | Root status, version (`5.0.0-unified`), features & integration readiness | None | None |
| `GET` | `/health` | System + DB connectivity + non-secret integration readiness flags | None | `DATABASE_URL` (defaults to SQLite) |
| `GET` | `/db-health` | Executes `SELECT 1` against configured SQLAlchemy engine | None | `DATABASE_URL` |

---

## 2. Voice & Calling Endpoints

| Method | Endpoint | Request | Response | External Deps | Env Vars |
|---|---|---|---|---|---|
| `GET` | `/calls/health` | — | `{"services": {"stt": ..., "llm": ..., "tts": ...}}` | Optional local STT/LLM/TTS | `STT_API`, `LLM_API`, `TTS_API` |
| `POST` | `/calls/handle-turn` | Multipart form: `audio_file` (file), `call_id` (optional str) | `CallTurnResponse` (`transcript`, `department`, `response_text`, `audio_base64`, `complaint_id`) | STT, LLM, TTS services + DB | `STT_API`, `LLM_API`, `TTS_API`, `DATABASE_URL` |
| `POST` | `/complaints/` | `ComplaintQueryRequest` (`{"query": str}`) | `ComplaintQueryResponse` (`message`, `response`) | LLM service | `LLM_API` |

---

## 3. SmartRouter & Post-Call Analysis Endpoints

| Method | Endpoint | Request | Response | External Deps | Env Vars |
|---|---|---|---|---|---|
| `GET` | `/v1/router/health` | — | `{"status": "healthy", "service": "smart_router", "mode": "mock" \| "real", "timestamp": ...}` | Sarvam AI (optional) | `SARVAM_API_KEY` |
| `POST` | `/v1/router/route-call` | `SimpleRouterRequest` (`transcript`, `language`, `caller_phone`, `location`) | `SimpleRouterResponse` (`session_id`, `department`, `urgency`, `is_emergency`, `action`, `summary`, `confidence`) | Sarvam AI (falls back to mock) | `SARVAM_API_KEY`, `USE_MOCK_NLP` |
| `POST` | `/v1/router/route-call/batch` | List of `SimpleRouterRequest` (max 100) | Batch routing results | Sarvam AI (optional) | `SARVAM_API_KEY` |
| `GET` | `/api/v1/analysis/health` | — | Analyzer health | Sarvam AI (optional) | `SARVAM_API_KEY` |
| `POST` | `/api/v1/analysis/analyze-call` | `AnalyzeCallRequest` (`call_id`, `session_id`, `transcript`, `call_duration_seconds`, `caller_phone`, `detected_language`) | `AnalyzeCallResponse` (`success`, `analysis_id`, `classification`, `routing`, `summary`, `is_emergency`, `is_abuse`, `is_genuine_complaint`) | Sarvam AI (optional) | `SARVAM_API_KEY` |
| `POST` | `/api/v1/analysis/batch-analyze` | List of `AnalyzeCallRequest` | Batch analysis results | Sarvam AI (optional) | `SARVAM_API_KEY` |

---

## 4. Enhanced Grievance & DB Persistence Endpoints

| Method | Endpoint | Request | Response | Notes |
|---|---|---|---|---|
| `POST` | `/api/v1/enhanced/process-complaint` | `transcript`, `language`, `phone_number`, `state_code`, `session_id` | `session_id`, `complaint_id`, `vulgarity_check`, `summary`, `state_schemes`, `db_saved` | Handled by `enhanced_grievance_routes_db.py` (persists to `complaints` table) |
| `GET` | `/api/v1/enhanced/complaints` | Query params (`skip`, `limit`, `department`, `urgency`, `status`) | List of `Complaint` records | Reads from SQLAlchemy DB |
| `GET` | `/api/v1/enhanced/complaints/{complaint_id}` | Path `complaint_id: int` | Single `Complaint` record | `404` if not found |
| `PATCH` | `/api/v1/enhanced/complaints/{complaint_id}/status` | `{"status": str}` | Updated `Complaint` | `404` if not found |
| `GET` | `/api/v1/enhanced/analytics/summary` | — | Aggregated counts by department, urgency, status | Reads from SQLAlchemy DB |
| `POST` | `/api/v1/enhanced/check-vulgarity` | `transcript`, `session_id` | Vulgarity check result & warning count | In-memory session warnings |
| `POST` | `/api/v1/enhanced/generate-summary` | `transcript`, `language`, `style` | Structured AI summary | Optional `SARVAM_API_KEY` |
| `POST` | `/api/v1/enhanced/get-state-schemes` | `state_code`, `category` | Matching government schemes | Optional `GROK_API_KEY` (local fallback) |
| `GET` | `/api/v1/enhanced/session-status/{session_id}` | Path `session_id` | Session warning state | — |
| `POST` | `/api/v1/enhanced/reset-warnings/{session_id}` | Path `session_id` | Reset confirmation | — |
| `GET` | `/api/v1/enhanced/health` | — | Enhanced grievance service health | — |

---

## 5. SMS, QR & Webhook Endpoints

| Method | Endpoint | Request | Response | Error Cases | Env Vars |
|---|---|---|---|---|---|
| `GET` | `/sms/health` | — | `twilio_configured`, `dry_run`, `s3_qr_enabled`, `public_base_url_configured` | — | `TWILIO_*`, `SMS_DRY_RUN`, `USE_S3_FOR_QR` |
| `POST` | `/sms/send-ticket` | `SendTicketSMSRequest` (`to`, `custom_text`, `ticket_id`, `session_id`, `qr_link`, `include_qr_image`, `dry_run`, `id`, `issue`, `location`, `priority`, `status`, `created_at`, `updated_at`) | `SendTicketSMSResponse` (`success`, `to`, `ticket_id`, `body`, `qr_link`, `media_url`, `status`, `sid`, `detail`) | `400` invalid phone / missing `qr_link` when `include_qr_image=true`; `500` missing Twilio/S3/base URL config | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `TWILIO_PUBLIC_BASE_URL`, `SMS_DRY_RUN`, `USE_S3_FOR_QR`, `AWS_*` |
| `POST` | `/sms/webhook/status` | Twilio form-encoded status callback (`MessageSid`, `MessageStatus`, `ErrorCode`) | `{"received": true, "message_sid": ..., "status": ..., "error_code": ...}` | `403` invalid `X-Twilio-Signature` (when `TWILIO_AUTH_TOKEN` is set) | `TWILIO_AUTH_TOKEN` |
| `POST` | `/sms/webhook/inbound` | Twilio form-encoded inbound SMS (`MessageSid`, `From`, `Body`) | `{"received": true, "message_sid": ..., "from": ..., "body": ...}` | `403` invalid `X-Twilio-Signature` (when `TWILIO_AUTH_TOKEN` is set) | `TWILIO_AUTH_TOKEN` |
| `GET` | `/public/qr/{filename}` | Static file request | PNG QR code image | `404` if file missing | `QR_IMAGE_DIR` |
