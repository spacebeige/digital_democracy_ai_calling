#!/usr/bin/env bash
set -euo pipefail
TARGET_REF="${1:-HEAD~1}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "${ROOT_DIR}"
git checkout "${TARGET_REF}"
"${ROOT_DIR}/infrastructure/cloud/oracle/deploy.sh"
