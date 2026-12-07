# Cloudflare Pages Rollback & Redeployment

## Instant Rollback (Zero Downtime)
1. Open **Cloudflare Dashboard → Workers & Pages → `<project>` → Deployments**.
2. Locate the last known healthy deployment.
3. Click **⋮ → Rollback to this deployment**.

## Git-Based Rollback
```bash
git checkout implementationv5
git revert <bad_commit_sha>
git push origin implementationv5
```
Cloudflare Pages automatically rebuilds and redeploys `frontend/dist`.
