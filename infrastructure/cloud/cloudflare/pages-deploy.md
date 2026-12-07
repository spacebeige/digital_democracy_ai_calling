# Cloudflare Pages Deployment (Git Integration)

## Repository & Build Settings
- **GitHub Repository**: `spacebeige/inbound_outbound_calling` (public)
- **Production Branch**: `implementationv5`
- **Root Directory**: `frontend`
- **Framework Preset**: `React (Vite)`
- **Build Command**: `npm run build`
- **Build Output Directory**: `dist`
- **SPA Routing Fallback**: `frontend/public/_redirects` (`/* /index.html 200`)

## Cloudflare Dashboard Steps (Pages Frontend Only)
1. Open **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**.
2. Select `spacebeige/inbound_outbound_calling`.
3. Set **Production branch** to `implementationv5`.
4. Set **Root directory** to `frontend`, **Build command** to `npm run build`, and **Build output directory** to `dist`.
5. Add **Environment variables** (Production & Preview) using only browser-safe values from `environment-checklist.md`.
6. Click **Save and Deploy**. Every push to `implementationv5` triggers a production deploy; other branches generate preview `*.pages.dev` URLs automatically.

## Disconnecting Unwanted Workers Builds (`inbound-outbound-calling`)
Repository file deletion alone does not disconnect Cloudflare's dashboard Git integration. To disconnect the unwanted Workers Builds project in the Cloudflare Dashboard:
1. Open **Cloudflare Dashboard → Workers & Pages → `inbound-outbound-calling` → Settings → Builds → Disconnect**.
2. If access is managed via the **Cloudflare Workers and Pages** GitHub App and you want to restrict it without revoking unrelated projects:
   - Open **GitHub → Settings → Applications → Cloudflare Workers and Pages → Configure → Repository access**.
   - Keep **Only select repositories** enabled and remove only the unwanted repository if Pages is not using it, or disconnect the Workers project directly inside Cloudflare Dashboard while keeping the Pages project connected.
