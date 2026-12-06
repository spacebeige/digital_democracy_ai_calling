# Live Integration & Provider Validation Results

**Executed via:** `backend/app/services/provider_validator.py` & live HTTP requests against `uvicorn app.main:app` (`127.0.0.1:8000`) and Vite (`127.0.0.1:5173`).

---

## 1. Provider Validation Matrix

| Provider | Credentials | Authentication | Real API Test | Status | Observed Details |
|---|---|---|---|---|---|
| **NeonDB / PostgreSQL** | SET | PASS | PASS | **PASS** | Connected to NeonDB (`neon=True`), initialized/verified all 7 tables (`complaints`, `users`, `idempotency_records`, `sms_delivery_records`, `webhook_events`, `consent_records`, `audit_logs`), nested rollback passed |
| **Groq (`openai/gpt-oss-20b`)** | SET | PASS | PASS | **PASS** | Plain chat completion (`GROQ_OK`) and `response_format={"type":"json_object"}` passed (`1231.7 ms`) |
| **Sarvam AI (`sarvam-105b`)** | SET | PASS | PASS | **PASS** | Fixed hardcoded `"sarvam-1"` → `"sarvam-105b"`; EN/HI/MR classification passed (`2057.9 ms`) |
| **xAI Grok** | SET | FAIL | FAIL | **FAIL** | `https://api.x.ai/v1/chat/completions` returned `HTTP 400: Incorrect API key provided` (`330.4 ms`) |
| **ElevenLabs** | MISSING | N/A | NOT_RUN | **NOT CONFIGURED** | `ELEVENLABS_API_KEY` not set |
| **Twilio SMS/MMS** | MISSING | N/A | NOT_RUN | **NOT CONFIGURED** | `TWILIO_*` not set; `SMS_DRY_RUN=true` active; mocked/dry-run pipeline verified |
| **AWS S3** | MISSING | N/A | NOT_RUN | **NOT CONFIGURED** | `AWS_*` not set; `USE_S3_FOR_QR=false` (local `/public/qr` active); mocked `boto3` verified |
| **Redis** | SET | FAIL | FAIL | **BLOCKED** | `REDIS_URL` set, local Redis server unreachable (`ConnectionError`) |
| **Asterisk SIP/ARI** | MISSING | N/A | NOT_RUN | **NOT CONFIGURED** | `asterisk` binary not installed on macOS; `py_compile` & mocked `/calls/handle-turn` pass |
