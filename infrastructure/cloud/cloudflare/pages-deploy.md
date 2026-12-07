# Cloudflare Pages Deployment (Git Integration)

## Repository & Build Settings
- **GitHub Repository**: `spacebeige/digital_democracy_ai_calling` (public)
- **Production Branch**: `implementationv5`
- **Root Directory**: `frontend`
- **Framework Preset**: `React (Vite)`
- **Build Command**: `npm run build`
- **Build Output Directory**: `dist`
- **SPA Routing Fallback**: `frontend/public/_redirects` (`/* /index.html 200`)

## Cloudflare Dashboard Steps
1. Open **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**.
2. Select `spacebeige/digital_democracy_ai_calling`.
3. Set **Production branch** to `implementationv5`.
4. Set **Root directory** to `frontend`, **Build command** to `npm run build`, and **Build output directory** to `dist`.
5. Add **Environment variables** (Production & Preview) using only browser-safe values from `environment-checklist.md`.
6. Click **Save and Deploy**. Every push to `implementationv5` triggers a production deploy; other branches generate preview `*.pages.dev` URLs automatically.

## CLI Alternative (Wrangler)
```bash
cd frontend
npx wrangler login
npm run build
npx wrangler pages deploy dist --project-name=awaaz-portal --branch=implementationv5
```
