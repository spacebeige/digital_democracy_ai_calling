# User Role Permission Matrix (`v5.1`)

Enforced on **both** FastAPI backend (`require_roles(...)`) and React frontend (`ProtectedRoute` + `Layout`).

| Capability / Route | `ADMIN` | `OPERATOR` | `ANALYST` | `CITIZEN` |
|---|---|---|---|---|
| View Overview (`/`, `/api/v1/ops/overview`) | Yes | Yes | Yes | No (`403`) |
| Voice History & SmartRouter (`/voice`, `/api/v1/ops/calls`, `/v1/router/*`) | Yes | Yes | Yes | No (`403`) |
| Post-Call Analysis (`/api/v1/analysis/*`) | Yes | Yes | Yes | No (`403`) |
| Submit Grievance (`POST /api/v1/enhanced/process-complaint`, `/calls/handle-turn`) | Yes | Yes | No (`403`) | Yes |
| View All Grievances (`GET /api/v1/enhanced/complaints*`) | Yes | Yes | Yes | No (`403`) |
| Update Grievance Status (`PATCH /api/v1/enhanced/complaints/{id}/status`) | Yes | Yes | No (`403`) | No (`403`) |
| View SMS History & Health (`/sms/history`, `/sms/health`) | Yes | Yes | Yes | No (`403`) |
| Dispatch Ticket SMS (`POST /sms/send-ticket`) | Yes | Yes | No (`403`) | No (`403`) |
| View Contacts & Consent (`GET /sms/contacts`) | Yes | Yes | Yes | No (`403`) |
| Update Consent (`POST /sms/contacts/consent`) | Yes | Yes | No (`403`) | No (`403`) |
| View Analytics (`/analytics`) | Yes | Yes | Yes | No (`403`) |
| Manage Users & Audit Logs (`/admin`, `/auth/users*`, `/api/v1/ops/audit-logs`) | Yes | No (`403`) | No (`403`) | No (`403`) |
