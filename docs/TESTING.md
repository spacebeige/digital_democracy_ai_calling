# Testing & Verification Guide

## Automated Test Suites (No Live Telephony Required)
- **AWAAZ AudioSocket & Outbound Guards**:
  `python3 -m pytest awaaz/tests/test_playback_and_audiosocket.py -v`
- **Backend VoIP, Auth, RBAC, Callbacks & Voice Sessions**:
  `cd backend && python3 -m pytest tests/test_voip_call_routes.py tests/test_voice_sessions.py -v`
- **Frontend TypeScript & Vite Build**:
  `cd frontend && npm run build`

## Live Local Checks (Requires Running Docker Asterisk + Voice Engine)
- `python3 awaaz/live_conversation.py --status`
- `docker exec awaaz-asterisk asterisk -rx "pjsip show endpoints"`
- `python3 awaaz/outbound_call.py --ext 1002 --mode grievance --language auto` (when Zoiper `1002` is registered)
