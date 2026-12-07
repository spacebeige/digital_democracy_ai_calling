# Troubleshooting

- **ARI HTTP 401**: Verify `ASTERISK_ARI_USERNAME` and `ASTERISK_ARI_PASSWORD` in `.env` match `asterisk/ari.conf`.
- **Duplicate SIP Engine / Lock**: Run `python3 awaaz/live_conversation.py --status` or `--restart` (never manually delete `.sip_adapter.pid` while a live process holds it).
- **Local `curl` proxy error**: Use `curl --noproxy '*' http://127.0.0.1:8000/health` when `HTTP_PROXY` is set in the shell.
- **WebRTC ICE failure**: Confirm `icesupport = yes` in `asterisk/rtp.conf`, UDP `10000-10020` is open, and `WEBRTC_WS_URL` uses `wss://` on HTTPS origins.
- **Outbound `--mobile` rejected**: External mobile calls require `OUTBOUND_SIP_TRUNK` (or `TWILIO_VOICE_ENABLED=true`) and explicit consent.
