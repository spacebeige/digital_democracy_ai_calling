#!/usr/bin/env bash
set -euo pipefail

BASE_BRANCH="${1:-origin/main}"
TARGET_BRANCH="${2:-HEAD}"

git fetch origin main implementationv5 --quiet || true
COUNTS=$(git rev-list --left-right --count "${BASE_BRANCH}...${TARGET_BRANCH}")
BEHIND=$(echo "$COUNTS" | awk '{print $1}')
AHEAD=$(echo "$COUNTS" | awk '{print $2}')

echo "Sync check (${BASE_BRANCH} ... ${TARGET_BRANCH}): behind=${BEHIND}, ahead=${AHEAD}"
if [ "$BEHIND" -gt 0 ]; then
  echo "WARNING: ${TARGET_BRANCH} is behind ${BASE_BRANCH} by ${BEHIND} commit(s). Run sync_main_into_implementationv5.sh."
  exit 1
fi
echo "OK: ${TARGET_BRANCH} contains all commits from ${BASE_BRANCH}."
