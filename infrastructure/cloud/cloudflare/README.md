# AWAAZ Cloudflare Pages & Free-Tier Deployment Guide

## Architecture Overview
- **Frontend**: React + Vite (`frontend/`) deployed on **Cloudflare Pages** (`*.pages.dev`, free HTTPS + Git CI/CD + preview branches).
- **Database**: **Neon PostgreSQL** (free tier, SSL required).
- **Backend**: **FastAPI (`backend/app/main.py`)** on a persistent Python host (or temporary `cloudflared` tunnel for demos). See `../backend/deployment.md`.
- **Voice & Telephony**: **Asterisk 23.5.0 + `awaaz/live_conversation.py --sip`** (canonical single engine on AudioSocket `:8090` + ARI `:8088`).

> **Important Network Limitation**: Cloudflare Tunnel supports HTTP/HTTPS/WSS traffic only. It does **not** tunnel arbitrary SIP UDP (`5060`) or RTP UDP (`10000-10020`) media. For public Android Zoiper (`1002`) and browser WebRTC (`2001`) audio, Asterisk must run on a host with reachable UDP/TLS/RTP ports (and TURN if behind strict symmetric NAT).
