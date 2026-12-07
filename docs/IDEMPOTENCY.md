# Idempotency & Transaction Safety (`implementationv5`)

## 1. Database-Backed Idempotency (`idempotency_records`, `sms_delivery_records`, `webhook_events`)
Implemented in `backend/app/services/idempotency_service.py` and `backend/app/models.py`:

1. **SMS Dispatch (`POST /sms/send-ticket` with `Idempotency-Key` header):**
   - Scoped key `sms_send_ticket:<key>` is checked in `idempotency_records`.
   - Payload SHA-256 hash is compared: matching payload returns the cached response without calling Twilio again; mismatched payload returns **HTTP `409 Conflict`**.
   - `sms_delivery_records` enforces unique constraints on both `message_sid` and `idempotency_key`.
2. **Complaint Submission (`POST /api/v1/enhanced/process-complaint` with `Idempotency-Key` header):**
   - Scoped key `enhanced_process_complaint:<key>` prevents duplicate `complaints` rows on client retries or concurrent submissions.
3. **Webhook Processing (`POST /sms/webhook/status`, `POST /sms/webhook/inbound`):**
   - `webhook_events.event_sid` (`UNIQUE` index) guarantees at-most-once processing under concurrent/retried Twilio callbacks via `IntegrityError` handling.
4. **Transaction Safety:**
   - `DatabaseSessionMiddleware` rolls back any uncommitted or failed transactions and returns structured `503` responses on `SQLAlchemyError`.
