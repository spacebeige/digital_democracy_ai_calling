#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "${ROOT_DIR}"
git pull --ff-only origin implementationv5
"${ROOT_DIR}/infrastructure/cloud/oracle/deploy.sh"
