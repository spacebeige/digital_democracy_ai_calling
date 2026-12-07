#!/usr/bin/env bash
set -euo pipefail
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_DIR="/opt/awaaz-backups/${STAMP}"
mkdir -p "${OUT_DIR}"
cp -a asterisk/ "${OUT_DIR}/asterisk/"
cp -a data/citizen_knowledge/ "${OUT_DIR}/citizen_knowledge/"
echo "[OCI] Backed up configs and knowledge base to ${OUT_DIR}. NeonDB snapshots are managed via Neon."
