#!/usr/bin/env bash
set -euo pipefail

CURRENT=$(git rev-parse --abbrev-ref HEAD)
if [ "$CURRENT" != "implementationv5" ]; then
  echo "ERROR: Switch to 'implementationv5' before syncing (current: ${CURRENT})."
  exit 1
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "ERROR: Uncommitted changes detected. Commit or stash cleanly before syncing."
  exit 1
fi

git fetch origin main implementationv5
echo "Merging origin/main into implementationv5 (--no-ff, preserving history)..."
if git merge --no-ff origin/main; then
  echo "SUCCESS: origin/main merged cleanly into implementationv5."
else
  echo "CONFLICT: Resolve conflicts manually, test, and run 'git commit'. Never use --force."
  exit 1
fi
