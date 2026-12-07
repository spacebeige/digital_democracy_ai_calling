# Database & Persistence (`Neon PostgreSQL` / `SQLite`)

- **Models (`backend/app/models.py`)**: `UserAccount`, `VoiceSession`, `Grievance`, `Ticket`, `CallbackRequest`, `SMSDeliveryRecord`, `ConsentRecord`, `AuditEvent`.
- **Initialization**: `Base.metadata.create_all(bind=engine)` and safe additive column checks run in `backend/app/main.py` on startup.
- **Health**: `GET /health` checks `verify_database_connection()`; `GET /db-health` (Admin/Operator/Analyst) verifies active query execution.
- **Idempotency**: Callback requests deduplicate by `idempotency_key` / `request_uuid`; grievance ticket creation transitions state cleanly so a confirmed grievance generates exactly one ticket.
