# Asterisk Local Setup (macOS + Docker)

Asterisk 23.5.0 runs locally via Docker (`andrius/asterisk:latest`) with PJSIP, ARI, RTP, and AudioSocket enabled.

## Configuration Files
- `asterisk/pjsip.conf`: PJSIP UDP/TCP transports on port `5060`, LAN NAT (`192.168.68.103`), and local extensions `1001`, `1002`, `1003`.
- `asterisk/extensions.conf`: Dialplan `[internal]` with `1001`, `1002`, `1003`, `2000` (echo test), and `3000` (`Stasis(awaaz,inbound)`).
- `asterisk/ari.conf` & `asterisk/http.conf`: ARI enabled on port `8088`, bound strictly to `127.0.0.1:8088` on the host.
- `asterisk/rtp.conf`: RTP media ports `10000-10020/udp`.
- `awaaz/media/`: Cross-platform TTS media directory mounted into Asterisk at `/var/lib/asterisk/sounds/ai-generated`.

## Start / Stop Commands
```bash
./scripts/start_asterisk.sh
./scripts/stop_asterisk.sh
```

## Verify
```bash
docker exec awaaz-asterisk asterisk -rx "pjsip show endpoints"
docker exec awaaz-asterisk asterisk -rx "ari show status"
```
