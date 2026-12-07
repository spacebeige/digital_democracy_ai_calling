#!/usr/bin/env bash
set -euo pipefail

echo "=== AWAAZ Pre-Merge Verification ==="

if [ -n "$(git status --porcelain)" ]; then
  echo "WARNING: Uncommitted changes present:"
  git status --short
fi

if git diff --cached --name-only | grep -qE '(^|/)\.env($|\.)' && ! git diff --cached --name-only | grep -q '\.example$'; then
  echo "ERROR: Staged .env secret file detected! Unstage before committing."
  exit 1
fi

if git grep -nE 'AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|gsk_[0-9A-Za-z]{20,}' -- ':!.env*' ':!docs/' 2>/dev/null; then
  echo "ERROR: Potential hardcoded API key detected in tracked files!"
  exit 1
fi

echo "Running AWAAZ AudioSocket & outbound unit tests..."
python3 -m pytest awaaz/tests/test_playback_and_audiosocket.py -v

echo "Running Frontend TypeScript & Vite build..."
(cd frontend && npm run build)

echo "Pre-merge checks PASSED."
