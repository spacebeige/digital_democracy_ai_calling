# Production & Staging Deployment Architecture (`implementationv5`)

## 1. Runtime Separation (Backend vs Telephony)
- **FastAPI Backend (`backend/`):** Stateless HTTP/REST API (`uvicorn app.main:app --host 0.0.0.0 --port 8000`). Suitable for container platforms (Docker, ECS, Cloud Run, Railway, Fly.io, or VM behind Nginx). **Do not** deploy long-lived Asterisk telephony on serverless functions.
- **AWAAZ & Asterisk (`awaaz/`, `asterisk/`):** Stateful, low-latency SIP/RTP + AudioSocket (`8090/tcp`) + ARI (`8088`). Must run on a dedicated Linux VM/VPS or container host with persistent/shared media volumes and UDP RTP port ranges open.
- **Database:** Managed PostgreSQL (NeonDB or RDS) via `DATABASE_URL` with SSL (`?sslmode=require`) and automated snapshots.
- **QR / Recording Storage:** Set `USE_S3_FOR_QR=true` in multi-instance/ephemeral container deployments so QR PNGs are stored durably in S3 rather than local container disk.

## 2. Production Environment Posture
```ini
ENVIRONMENT=production
EXPOSE_DOCS=false
JWT_SECRET_KEY=<strong-random-64-char-secret>
TWILIO_WEBHOOK_STRICT=true
RATE_LIMIT_ENABLED=true
```
- Place FastAPI behind an HTTPS reverse proxy (Nginx / ALB / Cloudflare) forwarding `X-Forwarded-Proto: https`, `X-Forwarded-Host`, and `X-Request-ID`.
- Bootstrap the initial admin account once via `POST /auth/bootstrap` (with `X-Bootstrap-Secret` if `ADMIN_BOOTSTRAP_SECRET` is set), then create `OPERATOR`/`ANALYST` accounts via `POST /auth/users`.
