#!/usr/bin/env bash
set -euo pipefail

echo "=== AWAAZ Release Readiness Check (implementationv5 -> main) ==="
./scripts/git/audit_branches.sh
./scripts/git/check_branch_sync.sh origin/main implementationv5
./scripts/git/pre_merge_check.sh

echo "Running Backend VoIP & Voice Session tests..."
(cd backend && python3 -m pytest tests/test_voip_call_routes.py tests/test_voice_sessions.py -v)

echo "Release readiness checks PASSED. Ready for PR: implementationv5 -> main."
