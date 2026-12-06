# Digital Democracy AI — Unified Voice Calling & SMS Platform (`implementationv5`)

A unified multilingual AI Voice Calling, Grievance Redressal, Smart Routing, and Twilio SMS/QR Ticket Dispatch platform integrating `implementationv4` (Asterisk + AWAAZ voice pipeline) and `implementationv4_sms` (FastAPI SMS/MMS + QR + Managed Postgres/NeonDB).

## Key Capabilities

- **AI Voice & Telephony (`awaaz/`, `asterisk/`, `backend/app/routes/call_routes.py`):**
  - Asterisk SIP/ARI + AudioSocket real-time voice handling and GSM recording conversion.
  - Multilingual STT/TTS/NLP across 20+ Indian languages & code-mixed speech (Sarvam AI, Groq, ElevenLabs, Bhashini, HuggingFace, Ollama).
  - Layer 3 `SmartRouter` (`/v1/router/*`) and Post-Call Analysis (`/api/v1/analysis/*`).
- **Enhanced Grievance Processing & Persistence (`backend/app/routes/enhanced_grievance_routes_db.py`):**
  - Vulgarity detection, urgency scoring, state scheme matching, and SQLAlchemy persistence (`SQLite` or `PostgreSQL`/`NeonDB`).
- **SMS & QR Ticket Dispatch (`backend/app/routes/sms_routes.py`):**
  - `POST /sms/send-ticket` with E.164 normalization, Twilio SMS/MMS + text fallback, `dry_run` mode, and QR code generation (local `/public/qr` or AWS S3).
  - `POST /sms/webhook/status` & `POST /sms/webhook/inbound` with `X-Twilio-Signature` HMAC-SHA1 verification.

## Quick Start

### Backend (FastAPI)
```bash
cp .env.example backend/.env
pip install -r backend/requirements.txt
cd backend && uvicorn app.main:app --reload --port 8000
```

### Frontend (Operations Dashboard)
```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173` for the Operations Dashboard (or `http://localhost:8000/docs` in development for Swagger UI). Use **Bootstrap Admin** on the login page to create your initial `ADMIN` account when starting with a fresh database.

## Documentation

- [Repository Audit](docs/REPOSITORY_AUDIT.md)
- [Branch Comparison (`v4` vs `v4_sms`)](docs/BRANCH_COMPARISON.md)
- [Integration Architecture](docs/INTEGRATION_ARCHITECTURE.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Database Integration](docs/DATABASE_INTEGRATION.md)
- [API Keys & Environment Audit](docs/API_KEYS_AND_ENVIRONMENT.md)
- [Local Setup Guide](docs/LOCAL_SETUP.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Test Report](docs/TEST_REPORT.md)
- [Stabilization Report](docs/STABILIZATION_REPORT.md)
- [Security Architecture](docs/SECURITY_ARCHITECTURE.md)
- [Authentication & RBAC](docs/AUTHENTICATION_AND_RBAC.md)
- [India SMS Compliance](docs/INDIA_SMS_COMPLIANCE.md)
- [Webhook Security](docs/WEBHOOK_SECURITY.md)
- [Idempotency & Transactions](docs/IDEMPOTENCY.md)
- [Live Provider Testing](docs/LIVE_PROVIDER_TESTING.md)
- [Production Deployment](docs/PRODUCTION_DEPLOYMENT.md)
- [Operations Runbook](docs/OPERATIONS_RUNBOOK.md)
- [Independent Security Audit](docs/INDEPENDENT_SECURITY_AUDIT.md)
- [Frontend Architecture](docs/FRONTEND_ARCHITECTURE.md)
- [Dashboard API Integration](docs/DASHBOARD_API_INTEGRATION.md)
- [User Role Permission Matrix](docs/USER_ROLE_PERMISSION_MATRIX.md)
- [V5.1 Release Report](docs/V5_1_RELEASE_REPORT.md)
