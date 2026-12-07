# Database Integration & Reconciliation (`implementationv5`)

## 1. Discovered Database Systems Across Branches

Both `implementationv4` and `implementationv4_sms` share the same core persistence architecture, with `implementationv4_sms` upgrading the FastAPI backend for managed PostgreSQL/NeonDB:

1. **Primary FastAPI Backend DB (`backend/app/database.py` & `backend/app/models.py`)**
   - **Engines supported:** SQLite (`sqlite:///./complaints.db` default) and PostgreSQL / NeonDB (`postgresql://...` via `psycopg[binary]`).
   - **Pooling (`implementationv4_sms`):** `pool_pre_ping=True`, `pool_recycle=300`, plus `pool_size` (default `10`), `max_overflow` (default `20`), and `pool_timeout` (default `30`) for Postgres.
   - **Session Safety:** `DatabaseSessionMiddleware` (`backend/app/middleware/db_middleware.py`) attaches `request.state.db`, rolls back any uncommitted transactions, and returns HTTP `503` on `SQLAlchemyError` (identifying NeonDB when `neon.tech` is in `DATABASE_URL`).
   - **Table:** `complaints`
     - `id` (Integer PK, indexed)
     - `session_id` (String, indexed, nullable)
     - `phone_number` (String, nullable)
     - `issue` (Text)
     - `department` (String)
     - `status` (String, default `"pending"`)
     - `created_at` (DateTime, UTC)
     - Enhanced fields: `language`, `urgency`, `urgency_score` (Float), `emotion`, `summary` (Text), `category`, `state_code`, `vulgarity_detected` (Boolean), `warning_count` (Integer), `affected_area`, `response_time`.

2. **AWAAZ Telephony Local Store (`awaaz/src/session_store.py` & `awaaz/src/hooks/post_call.py`)**
   - **Engine:** Async SQLite (`aiosqlite`, default `awaaz.db`).
   - **Tables:** `tickets` (`ticket_id`, `session_id`, `phone_hash`, `lang`, `grievance_category`, `dept_assigned`, `priority`, `complaint_summary`, `state`, `created_at`) and `citizens` (`phone_hash` PK, `lang`, `accent_region`, `last_call`, `total_complaints`).
   - **Why kept separate:** Uses SHA-256 hashed caller ANIs for real-time Asterisk call state and low-latency local telephony hooks.

3. **Legacy / Standalone Postgres Scripts (`setup_database.py`, `database_router.py`, `migrate_database.py`)**
   - Standalone scripts using `DATABASE_URL` or `DB_HOST`/`DB_PORT`/`DB_NAME`/`DB_USER`/`DB_PASSWORD` for Postgres grievance/scheme tables.

---

## 2. Reconciliation Strategy

- **No destructive drops:** Existing `complaints` and `awaaz.db` tables are preserved.
- **Startup schema creation:** `Base.metadata.create_all(bind=engine)` runs in `backend/app/main.py` on startup to create `complaints` idempotently if missing.
- **Health verification:** `GET /db-health` and `GET /health` execute `SELECT 1` via `verify_database_connection()`.
- **Linking Voice & SMS:** Both `Complaint.session_id` and `SendTicketSMSRequest.session_id` / `ticket_id` use the same session/ticket identifiers, avoiding duplicate citizen/contact tables.
- **Data Migration (SQLite → PostgreSQL/NeonDB):**
  1. Set `DATABASE_URL=postgresql://user:pass@host:5432/dbname?sslmode=require` in `backend/.env`.
  2. Start the FastAPI app once (or run `python3 -c "from app.database import Base, engine; Base.metadata.create_all(bind=engine)"` from `backend/`) to create the `complaints` schema.
  3. Export/import existing SQLite rows if migrating historical local data.
