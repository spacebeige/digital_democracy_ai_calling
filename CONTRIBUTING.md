# Contributing to AWAAZ

## Branching Workflow
1. Always branch from the latest `implementationv5`:
   ```bash
   git checkout implementationv5
   git pull origin implementationv5
   git checkout -b feature/<short-topic>
   ```
2. Implement changes and add unit/integration tests.
3. Run `./scripts/git/pre_merge_check.sh` before pushing.
4. Open a Pull Request into `implementationv5`.
5. Never push directly to `main` or rewrite shared branch history (`--force`).

## Secret Hygiene
- Never commit `.env`, `.env.local`, `.pem`, `.key`, `client_secret_*.json`, or `awaaz/media/` recordings.
- Update `.env.example` / `frontend/.env.local.example` when introducing new environment variables.
