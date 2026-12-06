# Runtime Status & Startup Commands

## 1. Observed Runtime Verification
- **FastAPI Backend (`127.0.0.1:8000`):** Started cleanly against live NeonDB PostgreSQL.
  - `GET /` → `200` (`5.1.0-staging-hardened`, `X-Request-ID` header present)
  - `GET /health` → `200` (`status: ok`, `database: connected`)
  - `GET /db-health` (unauthenticated) → `401`
  - `GET /db-health` (authenticated `ADMIN`) → `200` (`{"status": "ok"}`)
  - `GET /auth/me` (authenticated `ADMIN`) → `200`
  - `GET /api/v1/ops/overview` (authenticated `ADMIN`) → `200`
  - `GET /sms/health` (authenticated `ADMIN`) → `200`
  - `POST /v1/router/route-call` (authenticated `ADMIN`) → `200` (`DEPT_WATER_001`, `CREATE_TICKET`)
- **React Frontend (`127.0.0.1:5173`):** Started cleanly via Vite (`200 OK`, `dist/` production build also verified).

## 2. Reproducible Startup Commands

### Backend
```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Frontend
```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

### Provider Activation Check
```bash
cd backend
python3 -m app.services.provider_validator
```
