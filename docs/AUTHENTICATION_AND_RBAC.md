# Authentication & Role-Based Access Control (`implementationv5`)

## 1. Roles & Permissions

| Role | Permitted Capabilities | Denied Capabilities |
|---|---|---|
| `ADMIN` | All endpoints, `/auth/users` creation, `/db-health`, `/sms/send-ticket`, analytics, complaint management | — |
| `OPERATOR` | `/sms/send-ticket`, `/sms/health`, `/db-health`, `/calls/*`, `/v1/router/*`, `/api/v1/analysis/*`, `/api/v1/enhanced/*` (read/update/analytics) | `/auth/users` |
| `ANALYST` | `/db-health`, `/sms/health`, `/v1/router/*`, `/api/v1/analysis/*`, `/api/v1/enhanced/complaints*`, `/api/v1/enhanced/analytics/summary` | `/sms/send-ticket`, `PATCH /complaints/{id}/status`, `/auth/users` |
| `CITIZEN` | Submit complaints/calls (`/complaints/`, `/calls/handle-turn`, `POST /api/v1/enhanced/process-complaint`) | `/db-health`, `/sms/send-ticket`, `GET /api/v1/enhanced/complaints*`, `/analytics/summary`, `/v1/router/*`, `/auth/users` |

## 2. Auth Endpoints
- `POST /auth/bootstrap` — Creates the initial `ADMIN` user **only** when `users` is empty (optionally guarded by `X-Bootstrap-Secret` matching `ADMIN_BOOTSTRAP_SECRET`).
- `POST /auth/login` — Verifies `bcrypt` password hash and returns `{"access_token", "token_type": "bearer", "role", "username"}`.
- `GET /auth/me` — Returns current authenticated principal.
- `POST /auth/users` — `ADMIN`-only user creation.
