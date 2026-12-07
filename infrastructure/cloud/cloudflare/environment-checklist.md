# Cloudflare Pages Environment Variable Checklist

## Frontend Public Variables (Safe for Browser Build)
Set these in **Cloudflare Pages → Settings → Environment variables**:
- `VITE_API_BASE_URL` — Public HTTPS URL of the FastAPI backend (e.g. `https://api.awaaz.example.com`)
- `VITE_GOOGLE_CLIENT_ID` — Google OAuth 2.0 Web Client ID (public)
- `VITE_SIP_WS_URL` — Public WSS endpoint for Asterisk WebRTC (e.g. `wss://sip.awaaz.example.com/asterisk-ws`)
- `VITE_SIP_DOMAIN` — Public Asterisk SIP domain
- `VITE_SIP_EXTENSION` — `2001`

## Forbidden in Frontend Variables (Backend-Only Secrets)
NEVER add these to Cloudflare Pages `VITE_*` variables:
- `DATABASE_URL` / Neon credentials
- `GROQ_API_KEY`, `SARVAM_API_KEY`
- `ASTERISK_ARI_PASSWORD`, `WEBRTC_SIP_PASSWORD`
- `TWILIO_AUTH_TOKEN`, `GOOGLE_CLIENT_SECRET`, `JWT_SECRET_KEY`
