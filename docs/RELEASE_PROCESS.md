# Release Process (`implementationv5` → `main`)

1. Ensure `implementationv5` is synchronized with `origin/main`:
   ```bash
   ./scripts/git/sync_main_into_implementationv5.sh
   ```
2. Run the full release-readiness check:
   ```bash
   ./scripts/git/release_readiness.sh
   ```
3. Update `CHANGELOG.md` with release highlights and verify `.env.example` templates.
4. Open a Pull Request from `implementationv5` → `main`.
5. Confirm local `./scripts/git/release_readiness.sh` passed and PR conversations are resolved.
6. Merge via **Merge Commit** (not squash) so `main` and `implementationv5` share a clean merge base.
7. Tag the release on `main` (e.g., `git tag v5.2.0 && git push origin v5.2.0`).

## Recommended GitHub Branch Protection
- **`main`**: Require PRs, require passing CI (`Backend`, `AWAAZ Voice`, `Frontend`, `Infra`), require resolved conversations, disallow force pushes and deletions.
- **`implementationv5`**: Require PRs for feature integration, require passing CI, disallow force pushes and deletions.
