# AWAAZ System Architecture

## Single Canonical Voice Engine
All real-time telephony (inbound Zoiper `1002`, inbound Browser WebRTC `2001`, and outbound callbacks) routes through **one** canonical process:
`python3 -u awaaz/live_conversation.py --sip`

- **Asterisk 23.5**: Handles SIP registration (`5060`), WebRTC DTLS-SRTP/ICE (`2001` via `:8088/ws`), RTP (`10000-10020/udp`), and transfers calls to `Stasis(awaaz,inbound|outbound)`.
- **ARI + AudioSocket (`awaaz/src/ari_client.py`, `awaaz/src/audiosocket_handler.py`)**: Binds channel UUIDs, bridges `ExternalMedia` to TCP `:8090`, streams 8 kHz/16 kHz PCM16 frames with per-session VAD isolation.
- **AI Pipeline**: Groq Whisper STT → Groq `openai/gpt-oss-20b` NLP + `voice_session_service` → Sarvam AI TTS → 8 kHz μ-law playback.
- **FastAPI Backend (`backend/app/main.py`)**: REST APIs for Auth/RBAC, Voice Sessions, Grievances, Schemes, Callbacks, VoIP status/origination, and Twilio SMS.
- **Neon PostgreSQL**: Persistent store for users, sessions, turns, tickets, callbacks, SMS records, and audit logs.
- **React + Vite Frontend (`frontend/`)**: Moneo-themed Citizen Portal (with SIP.js dialer) and Admin Operations Dashboard.
