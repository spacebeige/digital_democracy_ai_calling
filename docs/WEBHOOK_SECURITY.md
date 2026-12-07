# Webhook Security (`implementationv5`)

## 1. Twilio Webhook Endpoints
- `POST /sms/webhook/status` — Delivery status callbacks (`MessageSid`/`SmsSid`, `MessageStatus`/`SmsStatus`, `ErrorCode`).
- `POST /sms/webhook/inbound` — Citizen inbound SMS replies (`MessageSid`/`SmsSid`, `From`, `Body`).

## 2. Security Controls Implemented (`backend/app/routes/sms_routes.py`, `sms_service.py`)
1. **Official SDK `RequestValidator`:** Uses `twilio.request_validator.RequestValidator(TWILIO_AUTH_TOKEN).validate(url, params, signature)` when `twilio` is installed, with constant-time HMAC-SHA1 fallback.
2. **Fail-Closed Strict Mode:** When `TWILIO_WEBHOOK_STRICT=true` (automatic in `ENVIRONMENT=production`), missing `TWILIO_AUTH_TOKEN` fails closed with **HTTP `503`** instead of accepting unauthenticated requests.
3. **HTTPS-Only & Reverse-Proxy URL Reconstruction:** `_reconstruct_webhook_url()` honors `X-Forwarded-Proto` and `X-Forwarded-Host` so signature validation matches Twilio's external `https://` URL behind Nginx/load balancers, and rejects non-HTTPS webhooks in production (`403`).
4. **Account SID Verification:** When `TWILIO_ACCOUNT_SID` is configured, mismatched `AccountSid` values in webhook payloads are rejected with **HTTP `403`**.
5. **Replay / Duplicate Protection:** Every event is recorded in `webhook_events` (`event_sid` unique index: `status:<sid>:<status>` or `inbound:<sid>`). Duplicate retries return `{"received": true, "duplicate": true}` with zero duplicate side effects.
