# Cloudflare Workers deployment

The web dashboard runs as one Worker, `ecomsbd-web`, built with the OpenNext
adapter (`@opennextjs/cloudflare`). It is the only live web host.

The old Vercel project is no fallback any more: since November 2026 the Vercel
account is blocked, and `ecomsbd-web.vercel.app` and `scalemyprints.com` answer
402 `DEPLOYMENT_DISABLED` (checked 2026-11-23). Vercel's GitHub app still posts a
failing "Vercel" status on pull requests; it deploys nothing and blocks nothing
(`main` has no required checks).

Nothing deploys the Worker automatically: no Cloudflare build is connected to the
repository. After a merge to `main`, deploy from a clean checkout of `main` (below).

| Host | Serves |
| --- | --- |
| `ecomsbd.com` | Public site: `/` shows the product page; support, privacy and account deletion stay here. Workspace and auth paths redirect (307) to `app.` |
| `app.ecomsbd.com` | Seller workspace, unchanged behaviour |
| `www.ecomsbd.com` | 308 to `ecomsbd.com` |

The host rules live in `next.config.ts` and match only these hostnames. The API
is `https://api.ecomsbd.com/v1`; the old `https://api.scalemyprints.com/v1` stays
served as an alias (`docs/runbooks/API_DOMAIN_MIGRATION.md`).

## Deploy

From `apps/web`:

1. Log in once: `npx wrangler login`.
2. Provide the three public build values in `.env.production.local` (git-ignored)
   or in the shell: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`,
   `NEXT_PUBLIC_API_BASE_URL=https://api.ecomsbd.com/v1`. The Supabase values
   are the same as the Vercel project's. Deploy with the new API value only once
   `https://api.ecomsbd.com/health/live` answers (runbook steps 1–2); until then
   keep `https://api.scalemyprints.com/v1`.
3. `npm run cf:deploy`. The first deploy creates the three custom domains, their
   DNS records and certificates.

`cf:build` refuses to run while any `.env*` file here holds a variable other than
`NEXT_PUBLIC_*`, because the adapter copies every env-file variable into the
Worker. Move such a variable out (for example the `VERCEL_OIDC_TOKEN` that
`vercel link` writes to `.env.local`), or build from a clean checkout.

`npm run cf:preview` serves the build locally. While `wrangler.jsonc` lists the
custom domains, the preview presents every request as `ecomsbd.com`, so host
rules can only be checked against a preview without `routes`.

## The staff panel

`npx wrangler secret put ADMIN_PATH` sets the panel's address, once; a deploy keeps it. The
address is in no file of this repository (`docs/runbooks/STAFF_PANEL.md`).

## Outside this repository

- Supabase → Authentication → URL Configuration → Redirect URLs:
  `https://ecomsbd.com/**` and `https://app.ecomsbd.com/**`, next to the existing
  `https://ecomsbd-web.vercel.app/**`. Site URL: `https://app.ecomsbd.com`.
- Northflank secret group `ecomsbd-production`: `CORS_ALLOW_ORIGINS` includes
  `https://ecomsbd.com,https://app.ecomsbd.com`; restart `ecomsbd-api` after
  editing it, since group edits do not restart running containers.

## Free plan

No R2, KV, D1, Queues or Durable Objects. `/_next/static/*`, `/brand/*` and other
files in `.open-next/assets` are served without running the Worker. Prerendered
pages come from the read-only static-assets cache with cache interception, so
they skip loading the Next.js server. The bundle is about 2.08 MiB gzipped
(2126.6 KiB measured with `wrangler deploy --dry-run`, 2026-12-13), under the 3 MiB
free-plan limit. The glass program stops and reports if it passes 2600 KiB.

Rollback: `npx wrangler rollback` (the Vercel URL no longer serves anything).
