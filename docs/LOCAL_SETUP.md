# Local Development Setup (`implementationv5`)

## 1. Prerequisites
- Python 3.11+
- Optional: Docker & Docker Compose (for containerized Postgres/Redis/backend)
- Optional: `ffmpeg`, `libsndfile1`, `portaudio` (only needed for live microphone/audio recording in `awaaz/`)

---

## 2. Backend Setup (Unified Voice + Grievance + SMS API)

1. **Clone & checkout `implementationv5`:**
   ```bash
   git checkout implementationv5
   ```
2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. **Install backend dependencies:**
   ```bash
   pip install -r backend/requirements.txt
   ```
4. **Configure environment variables:**
   ```bash
   cp .env.example backend/.env
   ```
   For local mock/dry-run testing without external API keys, ensure `backend/.env` has:
   ```ini
   DATABASE_URL=sqlite:///./complaints.db
   USE_MOCK_NLP=true
   SMS_DRY_RUN=true
   ```
5. **Start the FastAPI server:**
   ```bash
   cd backend
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
6. **Verify:**
   - Swagger UI: `http://localhost:8000/docs`
   - System & integration readiness: `http://localhost:8000/health`
   - Database check: `http://localhost:8000/db-health`
   - SMS readiness: `http://localhost:8000/sms/health`

---

## 3. Running AWAAZ Voice Pipeline (Optional)
- For interactive voice CLI: `python3 interactive_voice_to_layer3_integrated.py` (requires `GROQ_API_KEY` or local Ollama, plus audio dependencies from `awaaz/requirements.txt`).
- For Asterisk ARI + AudioSocket engine: see `awaaz/config.yaml` and `awaaz/docker-compose.yml` (ports `8090` AudioSocket, `15000` Prometheus/health).
