# Operations Runbook (`implementationv5`)

## 1. Health & Monitoring Endpoints
- `GET /health` (public, non-secret): Returns `status` (`ok`/`degraded`), `database` (`connected`/`error`), and `integrations` readiness flags (`environment`, `sarvam_nlp`, `groq_llm`, `grok_schemes`, `elevenlabs_voice`, `twilio_sms`, `s3_qr_storage`).
- `GET /db-health` (`ADMIN`/`OPERATOR`/`ANALYST`): Executes `SELECT 1` against `DATABASE_URL`.
- `GET /sms/health` (`ADMIN`/`OPERATOR`/`ANALYST`): Reports Twilio/QR/webhook strictness configuration.

## 2. Structured Logging & PII Redaction
- Every request receives an `X-Request-ID` response header and emits a structured JSON log line (`request_id`, `method`, `path`, `status_code`, `latency_ms`, `actor`, `client_ip`).
- `redact_sensitive()` masks Bearer tokens, API keys, and phone numbers in logs and `audit_logs`.

## 3. Incident Response
- **Database 503s (`DatabaseSessionMiddleware`):** Check `GET /db-health`, verify `DATABASE_URL` and NeonDB/Postgres connection pool (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`).
- **Twilio Webhook 403s:** Verify `TWILIO_AUTH_TOKEN`, `TWILIO_ACCOUNT_SID`, and that the reverse proxy sends `X-Forwarded-Proto: https` and `X-Forwarded-Host` matching Twilio's configured webhook URL.
- **Twilio Webhook 503s:** `TWILIO_WEBHOOK_STRICT=true` is active while `TWILIO_AUTH_TOKEN` is unset. Configure `TWILIO_AUTH_TOKEN` and restart.
- **Rate Limit 429s:** Inspect `Retry-After` header; tune `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW_SECONDS` if legitimate traffic spikes.
