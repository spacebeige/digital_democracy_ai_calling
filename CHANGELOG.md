# Changelog

## [Unreleased] - `implementationv5`
### Added
- Reconciled `main` (`a82800a`) into `implementationv5` via merge commit, eliminating the `README.md` conflict.
- Removed automated GitHub Actions CI workflow (`.github/workflows/ci.yml`) and Cloudflare Workers Builds CLI/references while preserving Cloudflare Pages frontend hosting (`frontend/public/_redirects`) and local verification scripts (`scripts/git/`).
- Git workflow & release-readiness scripts under `scripts/git/`.
- Cloudflare Pages SPA fallback (`frontend/public/_redirects`), `CORS_ORIGIN_REGEX` for `*.pages.dev`, and cloud deployment guides under `infrastructure/cloud/`.
- Citizen self-registration (`POST /auth/register`) and `Sign Up` toggle in `LoginPage.tsx`.
- Browser WebRTC telephone dialer UI (`useWebRTCPhone.ts` + `CitizenPortalPage.tsx`) and Asterisk ICE/dialplan contexts.
- Single-instance SIP engine lifecycle management (`--status`, `--stop`, `--restart`) and `.sip_adapter.state.json` lock handling.
