# Branching Strategy

## Long-Lived Branches
- **`main`**: Stable production branch. Updated only via reviewed PRs from `implementationv5` (or urgent hotfix PRs synchronized back into `implementationv5`).
- **`implementationv5`**: Long-lived integration and staging branch. Must remain deployable and pass CI.

## Short-Lived Branches
Create from `implementationv5` using descriptive prefixes:
- `feature/browser-webrtc`
- `feature/admin-dashboard`
- `fix/asterisk-outbound`
- `docs/release-notes`

## Merge Policy
- **Feature → `implementationv5`**: Squash merge (or clean rebase + PR) after CI passes.
- **`main` ↔ `implementationv5`**: Always use **merge commits (`--no-ff`)** when synchronizing long-lived branches. Never repeatedly squash `implementationv5` into `main`—doing so causes previously merged commits to reappear as conflicts in future PRs.
- **Never** force-push or rewrite shared history on `main` or `implementationv5`.
