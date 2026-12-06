# Dashboard API Integration Contract (`v5.1`)

| Dashboard Page | Backend Endpoint | Method | Roles Permitted |
|---|---|---|---|
| `LoginPage` | `/auth/login`, `/auth/bootstrap`, `/auth/me` | `POST`, `POST`, `GET` | Public (`/login`, `/bootstrap` when empty), Authenticated (`/me`) |
| `DashboardPage` | `/api/v1/ops/overview` | `GET` | `ADMIN`, `OPERATOR`, `ANALYST` |
| `VoiceOperationsPage` | `/api/v1/ops/calls`, `/v1/router/route-call`, `/api/v1/analysis/analyze-call` | `GET`, `POST`, `POST` | `ADMIN`, `OPERATOR`, `ANALYST` |
| `SmsOperationsPage` | `/sms/health`, `/sms/history`, `/sms/send-ticket` | `GET`, `GET`, `POST` | `GET`: `ADMIN`/`OPERATOR`/`ANALYST`; `POST`: `ADMIN`/`OPERATOR` |
| `GrievancesPage` | `/api/v1/enhanced/process-complaint`, `/api/v1/enhanced/complaints`, `/api/v1/enhanced/complaints/{id}/status` | `POST`, `GET`, `PATCH` | `POST`: `ADMIN`/`OPERATOR`/`CITIZEN`; `GET`: `ADMIN`/`OPERATOR`/`ANALYST`; `PATCH`: `ADMIN`/`OPERATOR` |
| `ContactsPage` | `/sms/contacts`, `/sms/contacts/consent` | `GET`, `POST` | `GET`: `ADMIN`/`OPERATOR`/`ANALYST`; `POST`: `ADMIN`/`OPERATOR` |
| `CampaignsPage` | `/api/v1/ops/overview` (compliance gate view) | `GET` | `ADMIN`, `OPERATOR` |
| `AnalyticsPage` | `/api/v1/ops/overview` | `GET` | `ADMIN`, `OPERATOR`, `ANALYST` |
| `AdminPage` | `/auth/users`, `/auth/users/{id}`, `/api/v1/ops/audit-logs`, `/health` | `GET`/`POST`/`PATCH` | `ADMIN` (`/health` public) |
