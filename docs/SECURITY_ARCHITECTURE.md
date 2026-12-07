# Security Architecture (`implementationv5`)

## 1. Overview
`implementationv5` enforces defense-in-depth across the FastAPI backend (`backend/app/security.py`, `backend/app/middleware/observability_middleware.py`, `backend/app/middleware/db_middleware.py`):
1. **Authentication:** HS256 JWT Bearer tokens signed with `JWT_SECRET_KEY` (fail-closed `RuntimeError` if unset when `ENVIRONMENT=production`).
2. **Password Security:** `bcrypt` salted hashing (`hash_password` / `verify_password`); plaintext passwords are never stored.
3. **Role-Based Access Control (RBAC):** Four roles (`ADMIN`, `OPERATOR`, `ANALYST`, `CITIZEN`) enforced via FastAPI dependencies (`require_roles(...)`).
4. **Rate Limiting:** Thread-safe sliding-window limiter (`ObservabilityAndRateLimitMiddleware`, `RATE_LIMIT_REQUESTS` per `RATE_LIMIT_WINDOW_SECONDS`, returning `429` + `Retry-After`).
5. **Production Docs Lock-Down:** `/docs`, `/redoc`, and `/openapi.json` are disabled automatically when `ENVIRONMENT=production` (or `EXPOSE_DOCS=false`).
6. **Audit Logging & PII Redaction:** Security/SMS/user events are persisted in `audit_logs`, and `redact_sensitive()` masks Bearer tokens, API keys (`sk_`, `gsk_`, `AC...`, `AKIA...`), and phone numbers before logging.
7. **Webhook Security:** Fail-closed Twilio signature verification (`TWILIO_WEBHOOK_STRICT=true`), HTTPS enforcement in production, `AccountSid` verification, and `WebhookEvent` deduplication.

## 2. Public vs Protected Endpoints
- **Public:** `GET /`, `GET /health` (non-secret status only), `POST /auth/login`, `POST /auth/bootstrap` (only when `users` table is empty), `GET /public/qr/*`, and Twilio-signed `POST /sms/webhook/status` & `POST /sms/webhook/inbound`.
- **Protected:** `/db-health`, `/complaints/`, `/calls/*`, `/v1/router/*`, `/api/v1/analysis/*`, `/api/v1/enhanced/*`, `/sms/send-ticket`, `/sms/health`, `/auth/me`, `/auth/users`.
