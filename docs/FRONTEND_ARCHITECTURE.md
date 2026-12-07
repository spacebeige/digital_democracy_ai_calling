# Frontend Architecture (`frontend/` — v5.1)

## 1. Stack
- **Framework:** React 19 + TypeScript + Vite 6
- **Styling:** Tailwind CSS v4 (`@tailwindcss/vite`, neutral graphite/slate industrial palette)
- **Routing:** React Router DOM v7 (`BrowserRouter`, `ProtectedRoute`)
- **Data Fetching:** TanStack Query v5 + centralized Axios client (`src/api/client.ts`)
- **Charts & Icons:** Recharts + Lucide React

## 2. Structure
- `src/api/client.ts` — Centralized Axios instance attaching `Authorization: Bearer <token>`, `X-Request-ID`, 401 session expiration handler, and single-retry policy for transient `GET` `502`/`503` errors.
- `src/auth/AuthContext.tsx` — Session state (`sessionStorage` + memory), `/auth/login`, `/auth/me` verification, `logout()`, `hasRole()`.
- `src/components/Layout.tsx` & `ProtectedRoute.tsx` — Role-filtered sidebar navigation and route-level guards.
- `src/pages/` — `LoginPage`, `DashboardPage`, `VoiceOperationsPage`, `SmsOperationsPage`, `GrievancesPage`, `ContactsPage`, `CampaignsPage`, `AnalyticsPage`, `AdminPage`.

## 3. Security Notes
- JWT tokens are stored in `sessionStorage` + memory (not `localStorage`), cleared automatically on 401 or logout.
- Backend API keys (`SARVAM_API_KEY`, `TWILIO_AUTH_TOKEN`, etc.) are never exposed to the browser; only `VITE_API_BASE_URL` is configured on the frontend.
- All role checks in the UI are mirrored and enforced server-side in FastAPI.
