# Recommended GitHub Branch Protection Rules

Configure under **GitHub Repository → Settings → Branches → Add branch protection rule**:

## 1. `main` (Production)
- **Require a pull request before merging**: Enabled (at least 1 approval).
- **Dismiss stale pull request approvals when new commits are pushed**: Enabled.
- **Require branches to be up to date before merging**: Enabled.
- **Require conversation resolution before merging**: Enabled.
- **Do not allow bypassing the above settings**: Enabled.
- **Allow force pushes**: Disabled.
- **Allow deletions**: Disabled.

## 2. `implementationv5` (Integration / Staging)
- **Require a pull request before merging**: Enabled for feature branches.
- **Allow force pushes**: Disabled.
- **Allow deletions**: Disabled.

> Note: Automated GitHub Actions checks were removed per repository policy; run `./scripts/git/release_readiness.sh` locally before merging PRs.
