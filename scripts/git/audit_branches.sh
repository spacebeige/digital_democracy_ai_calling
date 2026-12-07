#!/usr/bin/env bash
set -euo pipefail

echo "=== Git Branch & Divergence Audit ==="
git fetch --all --prune || true
echo ""
echo "--- Working Tree ---"
git status --short --branch
echo ""
echo "--- Local & Remote Branches ---"
git branch -avv
echo ""
if git show-ref --verify --quiet refs/heads/main && git show-ref --verify --quiet refs/heads/implementationv5; then
  echo "--- Merge Base (main <-> implementationv5) ---"
  git merge-base main implementationv5 || true
  echo "--- Ahead/Behind Counts (main ... implementationv5) ---"
  git rev-list --left-right --count main...implementationv5 || true
  echo "--- Potential Merge Conflicts (dry-run merge-tree) ---"
  git merge-tree --write-tree main implementationv5 >/dev/null 2>&1 && echo "CLEAN: No merge conflicts" || echo "CONFLICT DETECTED between main and implementationv5"
fi
