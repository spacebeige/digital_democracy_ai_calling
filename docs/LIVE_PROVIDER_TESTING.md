# Live Provider Validation Procedure (`implementationv5`)

> **Safety Rule:** Always use dedicated test numbers and controlled test payloads. Never send unsolicited SMS or place automated calls to real citizens during validation.

| Provider | Required Credentials | Endpoint / Target | Test Request | Expected Response | Billing / Limits |
|---|---|---|---|---|---|
| **Twilio SMS** | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `SMS_DRY_RUN=false` | `POST /sms/send-ticket` | `{"to": "<verified_test_num>", "custom_text": "Test", "ticket_id": "LIVE-T1", "dry_run": false}` | `200`, `success=true`, `sid="SM..."`, `status="queued"` | Paid per SMS; India requires DLT |
| **Twilio MMS / QR** | Above + `TWILIO_PUBLIC_BASE_URL` (HTTPS) or `USE_S3_FOR_QR=true` | `POST /sms/send-ticket` (`include_qr_image=true`) | Include `qr_link` | `200` (US/CA MMS) or automatic text SMS fallback (`SMS_MMS_FALLBACK_TO_TEXT=true`) in India | MMS billed higher; not supported on Indian A2P |
| **AWS S3** | `USE_S3_FOR_QR=true`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME`, `AWS_S3_REGION` | `qr_service.generate_ticket_qr_media()` | Generate QR for `LIVE-S3-1` | Public HTTPS S3 URL returning `200 image/png` | Standard S3 storage/GET egress |
| **Sarvam AI** | `SARVAM_API_KEY`, `USE_MOCK_NLP=false` | `POST /v1/router/route-call` | Hindi/English grievance transcript | `200` with real Sarvam classification & department | Credit/token-based billing |
| **Groq** | `GROQ_API_KEY` | `awaaz/tests_root/test_groq_api.py` | Run with key set | Valid LLM JSON response | Free tier rate-limited; paid for scale |
| **Grok (xAI)** | `GROK_API_KEY` | `StateSchemesService(enable_grok=True)` | Query state schemes | Enriched scheme list | Paid xAI API |
| **ElevenLabs** | `ELEVENLABS_API_KEY` | `awaaz/tests_root/test_tts_providers.py` | Synthesize short test phrase | Valid audio bytes | Character-based billing |
| **NeonDB / Postgres** | `DATABASE_URL=postgresql://...?sslmode=require` | `GET /db-health` | Authenticated `ADMIN` GET | `200 {"status": "ok"}` | Free tier compute/storage limits |
| **Asterisk SIP** | `ASTERISK_HOST`, `ASTERISK_ARI_*` | Asterisk ARI (`8088`) + AudioSocket (`8090`) | Place test SIP extension call (`1002`) | Audio capture → STT → LLM → TTS playback | VPS/SIP trunk costs |
