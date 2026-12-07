#!/usr/bin/env bash
set -euo pipefail

echo "=== AWAAZ Health Check ==="
curl --noproxy '*' -sf http://127.0.0.1:8000/health && echo "" || echo "Backend DOWN"
docker exec awaaz-asterisk asterisk -rx "ari show apps" 2>/dev/null || echo "Asterisk DOWN"
lsof -nP -iTCP:8090 -sTCP:LISTEN || echo "AudioSocket 8090 NOT LISTENING"
