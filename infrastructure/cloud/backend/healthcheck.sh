#!/usr/bin/env bash
set -euo pipefail

BACKEND_URL="${1:-http://127.0.0.1:8000}"

echo "[CHECK] ${BACKEND_URL%/}/health"
curl --noproxy '*' -fsS "${BACKEND_URL%/}/health"
echo ""
