# Webhook Validation & Production Readiness Assessment (`implementationv5`)

## 1. Externally Accessible Webhook & Media Endpoints

| URL Path | Method | Provider | Signature / Auth | Required Env Vars | Expected Payload | Expected Response |
|---|---|---|---|---|---|---|
| `/sms/webhook/status` | `POST` | Twilio | `X-Twilio-Signature` HMAC-SHA1 (enforced when `TWILIO_AUTH_TOKEN` is set) | `TWILIO_AUTH_TOKEN` | Form-encoded: `MessageSid` / `SmsSid`, `MessageStatus` / `SmsStatus`, `ErrorCode` | `200`: `{"received": true, "message_sid": ..., "status": ..., "error_code": ...}`; `403` on invalid signature |
| `/sms/webhook/inbound` | `POST` | Twilio | `X-Twilio-Signature` HMAC-SHA1 (enforced when `TWILIO_AUTH_TOKEN` is set) | `TWILIO_AUTH_TOKEN` | Form-encoded: `MessageSid` / `SmsSid`, `From`, `Body` | `200`: `{"received": true, "message_sid": ..., "from": ..., "body": ...}`; `403` on invalid signature |
| `/public/qr/{filename}` | `GET` | Twilio MMS fetcher | Public read (unauthenticated) | `QR_IMAGE_DIR`, `TWILIO_PUBLIC_BASE_URL` (unless `USE_S3_FOR_QR=true`) | — | `200` `image/png` |

### Local Development Tunnel Requirements
- **When `SMS_DRY_RUN=true`:** No public tunnel is needed.
- **When testing live Twilio MMS QR (`include_qr_image=true`, `USE_S3_FOR_QR=false`) or Twilio callbacks locally:** A public HTTPS tunnel (e.g., `ngrok http 8000`) is required, and `TWILIO_PUBLIC_BASE_URL` must match the tunnel's HTTPS origin. Do **not** expose local dev servers without setting `TWILIO_AUTH_TOKEN` so webhook signature validation is active.

---

## 2. Production Readiness Evaluation

| Area | Current State in `implementationv5` | Production Gap / Risk | Status |
|---|---|---|---|
| **Authentication** | None on FastAPI routes (`/complaints/`, `/calls/*`, `/api/v1/*`, `/sms/send-ticket`) | Any network caller can submit grievances, read complaints, or trigger paid SMS dispatches | **BLOCKER** (must place behind API gateway/auth or add API key/JWT auth before public exposure) |
| **Authorization (RBAC)** | None | No separation between citizen-facing endpoints and admin/analytics/SMS dispatch | **BLOCKER** |
| **Secret Management** | Env-var driven (`backend/.env` / process env), `.gitignore` blocks `.env*` | Safe if injected via secret manager; never log or bake into Docker images | **PASS (Pattern)** |
| **Database Backups** | No automated backup script in repo | Relies on managed Postgres/NeonDB snapshots or external `pg_dump` | **PARTIAL** (use NeonDB/RDS automated backups in prod) |
| **Logging** | Python `logging` + `get_integration_status()` (no secret printing) | Plain-text logs; add structured JSON logging + PII redaction for phone numbers in prod | **PARTIAL** |
| **Error Handling** | `DatabaseSessionMiddleware` returns `503` on SQLAlchemy errors; routes return `400`/`404`/`500` | Solid baseline | **PASS** |
| **Rate Limiting** | None in FastAPI | Vulnerable to SMS/LLM cost abuse if exposed publicly | **BLOCKER** (add rate limiting via Nginx/API gateway or `slowapi`) |
| **Retry Behavior** | `tenacity` / `SARVAM_MAX_RETRIES` in NLP; MMS→SMS text fallback in `sms_service.py` | Good; Twilio webhook retries handled cleanly | **PASS** |
| **Idempotency** | `POST /sms/send-ticket` & `POST /api/v1/enhanced/process-complaint` are not idempotent on retries | Duplicate `Complaint` rows or duplicate SMS possible on client retry | **PARTIAL** (add idempotency key for SMS/ticket creation) |
| **Webhook Security** | HMAC-SHA1 `X-Twilio-Signature` verified when `TWILIO_AUTH_TOKEN` is set (`403` on mismatch) | Note: if running behind reverse proxy/TLS terminator, ensure `X-Forwarded-Proto` is honored so `request.url` matches Twilio's `https://` URL | **PASS (with proxy header note)** |
| **Privacy & Retention** | `awaaz.db` hashes caller ANIs (`hash_phone`); `backend` `complaints` stores raw `phone_number` & `issue`; local QR PNGs & `asterisk/wsl_recordings/` persist on disk | Define retention/TTL cleanup for `backend/data/qr/*.png` and call recordings | **PARTIAL** |
| **Deployment & Recovery** | `Dockerfile` & `docker/docker-compose.yml` fixed and consistent; `/health` & `/db-health` ready | Ready for staging/containerized deployment once auth & rate limiting are added | **PASS (Staging)** / **BLOCKED (Public Prod)** |
