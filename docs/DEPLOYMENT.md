# Deployment Guide (`implementationv5`)

## 1. Containerized Deployment (Docker / Compose)

The repository includes `Dockerfile` (FastAPI backend on port `8000`) and `docker/docker-compose.yml` (Backend + PostgreSQL 16 + Redis 7 + Nginx + optional mock Sarvam service).

### Build & Run
```bash
docker compose -f docker/docker-compose.yml up --build -d
```

> **Note:** `Dockerfile` sets `PYTHONPATH=/app/backend:/app` and `WORKDIR /app/backend` so both `app.*` and `backend.*` imports resolve cleanly. `docker/docker-compose.yml` uses `DB_PASSWORD` (default `ritu123`) consistently across `ritu-main` and `postgres`.

---

## 2. Managed PostgreSQL (e.g., NeonDB)

1. Set `DATABASE_URL` in your production environment (e.g., `postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require`).
2. `backend/app/database.py` automatically enables connection pooling (`pool_pre_ping=True`, `pool_recycle=300`, `pool_size=10`, `max_overflow=20`).
3. On startup, `Base.metadata.create_all(bind=engine)` creates the `complaints` table if it does not exist. Verify with `GET /db-health`.

---

## 3. Webhook & Media Configuration (Twilio SMS/MMS)

1. **QR Code Hosting:**
   - **Option A (Local Static Mount):** Set `USE_S3_FOR_QR=false` and `TWILIO_PUBLIC_BASE_URL=https://your-domain.com`. QR images are served at `https://your-domain.com/public/qr/<filename>.png`.
   - **Option B (AWS S3 — recommended for multi-instance/ephemeral containers):** Set `USE_S3_FOR_QR=true`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME`, `AWS_S3_REGION`, and optionally `AWS_S3_PUBLIC_BASE_URL`.
2. **Twilio Webhooks:**
   - Status Callback URL: `https://your-domain.com/sms/webhook/status` (`POST`)
   - Inbound SMS URL: `https://your-domain.com/sms/webhook/inbound` (`POST`)
   - Ensure `TWILIO_AUTH_TOKEN` is set so `X-Twilio-Signature` validation is enforced (`403` on invalid signatures).

---

## 4. Production Checklist
- [ ] `DATABASE_URL` points to production PostgreSQL/NeonDB with SSL.
- [ ] `USE_MOCK_NLP=false` and `SARVAM_API_KEY` is set.
- [ ] `SMS_DRY_RUN=false`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` are set.
- [ ] `TWILIO_PUBLIC_BASE_URL` or `USE_S3_FOR_QR=true` (`AWS_*`) is configured for MMS QR images.
- [ ] `GET /health`, `GET /db-health`, and `GET /sms/health` return `200 OK`.
- [ ] `.env` files are excluded from version control and container images.
