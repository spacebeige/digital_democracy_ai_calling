# Recommended GitHub Branch Protection Rules

Configure under **GitHub Repository → Settings → Branches → Add branch protection rule**:

## 1. `main` (Production)
- **Require a pull request before merging**: Enabled (at least 1 approval).
- **Dismiss stale pull request approvals when new commits are pushed**: Enabled.
- **Require status checks to pass before merging**: Enabled:
  - `Backend API & DB Tests`
  - `AWAAZ AudioSocket & Outbound Tests`
  - `Frontend TypeScript, Lint & Build`
  - `Infrastructure & Secret Hygiene`
- **Require branches to be up to date before merging**: Enabled.
- **Require conversation resolution before merging**: Enabled.
- **Do not allow bypassing the above settings**: Enabled.
- **Allow force pushes**: Disabled.
- **Allow deletions**: Disabled.

## 2. `implementationv5` (Integration / Staging)
- **Require a pull request before merging**: Enabled for feature branches.
- **Require status checks to pass before merging**: Same 4 CI checks as above.
- **Allow force pushes**: Disabled.
- **Allow deletions**: Disabled.
