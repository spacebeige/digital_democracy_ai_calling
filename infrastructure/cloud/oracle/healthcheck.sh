#!/usr/bin/env bash
set -euo pipefail
docker ps --format "table {{.Names}}\t{{.Status}}"
docker exec awaaz-asterisk asterisk -rx "ari show apps" || true
docker exec awaaz-asterisk asterisk -rx "pjsip show contacts" || true
curl --noproxy '*' -sf http://127.0.0.1:8000/health || echo "Backend health check failed"
