#!/usr/bin/env bash
set -euo pipefail
# Provision Ubuntu ARM64 (VM.Standard.A1.Flex) with Docker, Compose, Node, and certbot
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg ufw certbot
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker "$USER"
fi
echo "[OCI] Bootstrap complete. Re-login for docker group if newly added."
