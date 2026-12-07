#!/usr/bin/env bash
set -euo pipefail
BACKUP_DIR="${1:?Usage: restore.sh <backup_dir>}"
cp -a "${BACKUP_DIR}/asterisk/." asterisk/
cp -a "${BACKUP_DIR}/citizen_knowledge/." data/citizen_knowledge/
echo "[OCI] Restored configs and knowledge base from ${BACKUP_DIR}."
