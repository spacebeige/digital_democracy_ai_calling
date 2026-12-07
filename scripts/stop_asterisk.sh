#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="awaaz-asterisk"
docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
echo "[AWAAZ] Stopped Asterisk container '${CONTAINER_NAME}'."
