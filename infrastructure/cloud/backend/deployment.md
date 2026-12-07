# Backend Hosting Audit & Free-Tier Deployment Guide

## Cloudflare Workers Python Compatibility Audit
The existing FastAPI backend (`backend/app/main.py`) is **not** a drop-in fit for Cloudflare Workers because it relies on:
- Synchronous SQLAlchemy + `psycopg2` connection pooling (`app/database.py`)
- Long-lived background/voice state and `httpx` / `aiohttp` Asterisk ARI orchestration
- Stateful rate-limiting & local QR/media file handling

Cloudflare Workers also cannot host Asterisk or the AudioSocket TCP `:8090` server.

## Recommended Free-Tier Hosting Options
1. **Persistent Free-Tier Python Host (Render / Koyeb / Fly.io free tier / Always-Free VM)**:
   - Run: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Note free-tier caveats: cold-start sleep after inactivity (15 min on Render Free), 512 MB RAM limits, and ephemeral disk (use Neon PostgreSQL for all persistent state).
2. **Temporary Demo via Cloudflare Tunnel (`cloudflared`)**:
   - Exposes local `http://127.0.0.1:8000` over HTTPS without opening router ports:
     `cloudflared tunnel --url http://127.0.0.1:8000`
   - Update `VITE_API_BASE_URL` in Cloudflare Pages to the generated `https://*.trycloudflare.com` URL.

## Required Backend Environment Variables
Set on the backend host (never in `frontend/`):
- `ENVIRONMENT=production`
- `DATABASE_URL=<neon-postgresql-url-with-sslmode=require>`
- `JWT_SECRET_KEY=<64-char-random-secret>`
- `CORS_ORIGINS=https://<your-pages-project>.pages.dev`
- `CORS_ORIGIN_REGEX=https://[a-zA-Z0-9-]+\.pages\.dev`
- `GROQ_API_KEY`, `SARVAM_API_KEY`, `GOOGLE_CLIENT_ID`, `ASTERISK_HOST`, `ASTERISK_ARI_USERNAME`, `ASTERISK_ARI_PASSWORD`, `TWILIO_*`
