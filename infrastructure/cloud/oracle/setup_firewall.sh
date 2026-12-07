#!/usr/bin/env bash
set -euo pipefail
# Open only SSH (22), HTTP/HTTPS (80/443), SIP (5060), and RTP (10000-10020/udp).
# ARI 8088 and AudioSocket 8090 remain private on awaaz_internal Docker bridge.
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 5060/tcp
sudo ufw allow 5060/udp
sudo ufw allow 10000:10020/udp
sudo ufw --force enable
sudo ufw status verbose
