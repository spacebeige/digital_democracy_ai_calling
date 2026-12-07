#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER_NAME="awaaz-asterisk"

docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
mkdir -p "${ROOT_DIR}/asterisk/sounds/ai-generated"
chmod -R 777 "${ROOT_DIR}/asterisk/sounds/ai-generated"

docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  -p 127.0.0.1:8088:8088 \
  -p 5060:5060/udp \
  -p 5060:5060/tcp \
  -p 10000-10020:10000-10020/udp \
  -v "${ROOT_DIR}/asterisk/pjsip.conf:/etc/asterisk/pjsip.conf:ro" \
  -v "${ROOT_DIR}/asterisk/extensions.conf:/etc/asterisk/extensions.conf:ro" \
  -v "${ROOT_DIR}/asterisk/http.conf:/etc/asterisk/http.conf:ro" \
  -v "${ROOT_DIR}/asterisk/ari.conf:/etc/asterisk/ari.conf:ro" \
  -v "${ROOT_DIR}/asterisk/rtp.conf:/etc/asterisk/rtp.conf:ro" \
  -v "${ROOT_DIR}/asterisk/sounds/ai-generated:/var/lib/asterisk/sounds/ai-generated" \
  andrius/asterisk:latest

echo "[AWAAZ] Started Asterisk container '${CONTAINER_NAME}'."
echo "[AWAAZ] ARI restricted to http://127.0.0.1:8088/ari"
echo "[AWAAZ] SIP PJSIP listening on port 5060 (UDP/TCP), RTP 10000-10020/UDP"
