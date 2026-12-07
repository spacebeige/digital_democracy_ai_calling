# Environment Variables Reference

## Root / Backend / Voice Engine (`.env`)
- **Database**: `DATABASE_URL` (Neon PostgreSQL URL with `?sslmode=require`, or `sqlite:///./complaints.db` for local dev/CI), `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`.
- **Auth & Security**: `ENVIRONMENT` (`development` | `production`), `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ADMIN_BOOTSTRAP_SECRET`, `CORS_ORIGINS`, `CORS_ORIGIN_REGEX`, `GOOGLE_CLIENT_ID`.
- **AI Providers**: `GROQ_API_KEY`, `GROQ_MODEL` (`openai/gpt-oss-20b`), `SARVAM_API_KEY`, `STT_PRIMARY`, `TTS_PRIMARY`, `USE_MOCK_NLP`.
- **Asterisk / AudioSocket**: `ASTERISK_HOST`, `ASTERISK_ARI_PORT` (`8088`), `ASTERISK_ARI_USERNAME`, `ASTERISK_ARI_PASSWORD`, `ASTERISK_STASIS_APP` (`awaaz`), `AUDIOSOCKET_HOST`, `AUDIOSOCKET_PORT` (`8090`), `ASTERISK_EXTERNAL_MEDIA_HOST`.
- **WebRTC**: `WEBRTC_WS_URL`, `WEBRTC_SIP_DOMAIN`, `WEBRTC_SIP_EXTENSION` (`2001`), `WEBRTC_SIP_PASSWORD`, `WEBRTC_STUN_URL`.
- **Outbound & SMS**: `OUTBOUND_SIP_TRUNK`, `TWILIO_VOICE_ENABLED`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `SMS_DRY_RUN`.

## Frontend Public Variables (`frontend/.env.local`)
Only browser-safe variables are allowed:
- `VITE_API_BASE_URL`
- `VITE_GOOGLE_CLIENT_ID`
- `VITE_SIP_WS_URL`
- `VITE_SIP_DOMAIN`
- `VITE_SIP_EXTENSION`
