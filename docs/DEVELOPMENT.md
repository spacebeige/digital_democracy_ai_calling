# Local Development Guide

## 1. Clone & Configure
```bash
git clone https://github.com/spacebeige/digital_democracy_ai_calling.git
cd digital_democracy_ai_calling
git checkout implementationv5
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
```

## 2. Start Services
- **Asterisk**: `docker compose up -d asterisk` (verify with `docker exec awaaz-asterisk asterisk -rx "pjsip show endpoints"`).
- **Canonical Voice Engine**: `python3 -u awaaz/live_conversation.py --sip` (check health with `--status`, stop with `--stop`, restart with `--restart`).
- **Backend**: `cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`.
- **Frontend**: `cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173`.
