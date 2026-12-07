# Oracle Cloud Infrastructure (OCI) ARM64 Deployment

Target: `VM.Standard.A1.Flex` (Ubuntu ARM64, Always Free eligible up to 2 OCPUs / 12 GB RAM, subject to OCI tenancy availability and idle reclamation policy).

## Security Boundaries
- Publicly exposed via Nginx TLS + UFW/VCN: `80/tcp`, `443/tcp` (WSS `/ws` + HTTPS frontend/API), `5060/udp+tcp` (SIP), `10000-10020/udp` (RTP).
- **Private only (`awaaz_internal`):** ARI (`8088`) and AudioSocket (`8090`) are never exposed to the public internet.

## Deployment Steps
1. Provision Ubuntu ARM64 VM and configure VCN Ingress Rules for `80`, `443`, `5060`, `10000-10020/udp`.
2. Run `./bootstrap.sh` and `./setup_firewall.sh`.
3. Place `.env` in the repo root (never commit secrets) and issue TLS certs via `certbot`.
4. Run `./deploy.sh` and install `systemd/awaaz-stack.service` for automatic reboot recovery.

## Cost Protection & Rollback
- **Always Free Target:** `VM.Standard.A1.Flex` (up to 2 OCPUs / 12 GB RAM within tenancy eligibility) + Nginx TLS reverse proxy (avoids paid OCI Load Balancer).
- **Potentially Chargeable External Resources:** Groq API, Sarvam API, Twilio SMS/Voice, NeonDB beyond free-tier storage/compute, and custom DNS/outbound data transfer if exceeded.
- **Rollback:** Run `./rollback.sh <previous_git_commit>` to revert and redeploy.
