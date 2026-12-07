# Local VoIP Demo Runbook

## 1. Start Asterisk
```bash
./scripts/start_asterisk.sh
```

## 2. Start Backend API (port 8000)
```bash
cd backend && python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 3. Start AWAAZ Voice Engine (AudioSocket :8090 + ARI)
```bash
cd awaaz && python3 main.py
```

## 4. Start Frontend Dashboard (port 5173)
```bash
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

## 5. Stop Services
```bash
./scripts/stop_asterisk.sh
```
