#!/usr/bin/env bash
set -euo pipefail

PAGES_URL="${1:?Usage: $0 https://<project>.pages.dev [https://<backend-url>]}"
BACKEND_URL="${2:-}"

for route in "/" "/login" "/citizen" "/dashboard" "/admin"; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "${PAGES_URL%/}${route}")
  echo "[PAGES] ${route} -> HTTP ${code}"
  [ "$code" = "200" ]
done

if [ -n "$BACKEND_URL" ]; then
  curl -fsS "${BACKEND_URL%/}/health" | head -c 300
  echo ""
fi
