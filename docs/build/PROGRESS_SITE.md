# WP-S build ledger (public site + role-based onboarding)
Brief: operator message 2026-12-10 ("New project: ecomsbd public site + role-based onboarding") · Rules: V4 §1.6 · Started: 2026-12-10 · Branch: `site/s0` (from main `a396ac7`)

Operator rules for this project: no production credentials or production changes without asking in chat; never overwrite a file not created in this project without checking `git log`; per WP only its tests + lint/typecheck; once at the end web tests, Flutter analyze and CI on the PR; release only on the operator's go (public market and creator sign-up flags stay as they are). Checkpoint 2 (home page screenshots) waits for the operator's approval before anything else is built.

## Now
WP: WP-S3 done (/sell, /earn, /how-it-works, /explore, beacon, sitemap); next WP-S4 (sign-up intent, login routing, persona switch). Operator approved the home 2026-12-10 with five changes and said to continue through step 3 without waiting; stop before release (step 4).

## Plan (WP-S0)
**Sitemap (apex ecomsbd.com; every page also under `/bn`).** `/` home (existing rewrite → `/ecomsbd`, content replaced) · `/sell` new · `/earn` exists, upgraded · `/deals`, `/deals/:slug` exist, visual upgrade only · `/@handle` (+ `/media-kit`) exist, visual upgrade only · `/explore` new public creator directory · `/fees` new · `/how-it-works` new · legal pages unchanged (`/terms`, `/privacy-policy`, `/account-deletion`, `/ecomsbd-support`). The four V5/V6 legal drafts in `app/terms/*.md` stay unpublished. `sitemap.ts`, hreflang, OG images and JSON-LD cover all of them.
**Route names vs WORKSPACE_ROUTES** (`(app)` folders + `sign-in`, `reset-password`): `sell`, `fees`, `how-it-works`, `explore` are free (checked 2026-12-10 against the 32 `(app)` folders). A `SITE_PUBLIC_ROUTES` list joins `MARKET_PUBLIC_ROUTES` in the collision test (`tests/market.test.mjs`). New app-origin pages: `signup` (added to the explicit list next to `sign-in` so the apex redirects it) and Seller Home at `(app)/home`.
**Web structure.** New pages in a route group `app/(site)/`; shared server components in `components/site/` (header, footer, path cards, deal card, channel card, bid table, earnings and hire timelines, fee table, FAQ) and two small client islands (tabs, placement frame). Data contract `lib/site-config.ts`: server fetch of `GET /v1/public/site-config` (no-store; the page is edge-cached by `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` from `next.config.ts`); API unreachable → everything off and fees hidden. Old home files (`app/ecomsbd/home.tsx`, `content.ts`, `home.module.css`, `store-links.*`, `mobile-menu.tsx`; created 2026-10-03/17, last changed 2026-11-25) are replaced, and `tests/site.test.mjs` moves to the new copy, keeping every honesty and canonical check.
**Components reused.** `lib/network.ts` (DealCard type, `money`, `perDelivered`, `toBangla`, `localPath`), `lib/channel.ts` (ChannelProfile), `lib/couriers.ts` (`LIVE_COURIERS`), the brand tokens in `globals.css`, `public/brand/*`. Fonts: Noto Sans Bengali + Reddit Sans, the two faces the Flutter app ships (`apps/mobile_flutter/assets/fonts`), self-hosted as WOFF2 subsets (no third-party font host). Workspace `components/market|hire/*` are client components tied to the session and API, so the site renders the same data shapes with its own server components instead.
**Bundle.** `SessionProvider` (Supabase JS) sits in the root layout and ships on every public page; it moves into the layouts that need it (`(app)`, `sign-in`, `reset-password`, `signup`, index) so the home stays ≤ 120 KB gzip JS.
**New backend pieces (after approval).**
1. `GET /v1/public/site-config` (no auth, 60 s in-process cache + `Cache-Control`): `market.public`, `market.creator_signup` OPEN|ALLOWLIST|CLOSED, `hire.{enabled,campaigns,direct,swarm,cpm,explore}`, `money.escrow_live` (settlement ESCROW + `market_escrow_enabled`), `disputes`, `verified_platforms` (`social_{youtube,meta→facebook/instagram,tiktok}_enabled`), `fees` (market seller bps per plan + promo, hire seller bps per plan, hire creator bps), `plans` (code, name, monthly price, key entitlements from `plan_catalog()`), `counts` (live deals, public creators; null below k = 5).
2. Public creator directory `GET /v1/public/market/creators` (published channel profiles only, behind `market_public_enabled`) for `/explore` and the home's "rising creators" strip.
3. Signup intent: `users.signup_intent` (SELLER|CREATOR) + `PUT /v1/me/signup-intent`; carried across the email OTP round trip in Supabase `user_metadata` and `?as=`.
4. `tenants.workspace_mode` NETWORK_SIMPLE|FULL (migration `a67001`, existing rows FULL), `PATCH` on the current shop (shop settings permission); navigation only, entitlements unchanged.
5. Creator waitlist: table `creator_waitlist` + `POST /v1/creators/waitlist` (signed-in, rate-limited).
6. Funnel events in `product_events`: landing_view, cta_click{role} (anonymous first-party beacon, no cookies, rate-limited), signup_started/completed{role}, creator_waitlist_joined, business_dashboard_enabled, first_deal, first_take, first_hire.

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-S0 | DONE | (this commit) | docs only | plan above |
| WP-S1 | AWAITING_APPROVAL | (this commit) | tsc + eslint (changed files); Playwright 390/1440 × BN/EN × flags off/on: no x-overflow, no console errors | home `/` + `/bn`; budgets below |
| WP-S1b | DONE | (this commit) | tsc + eslint (changed files); site-public + site + market tests; Playwright hero-fold check 1366×650 / 390×740 × BN/EN pass; screenshots no x-overflow, no console errors | operator's five changes: first glance (what/headline/subline/two role buttons), LIVE / EARLY_ACCESS / COMING_SOON, `/fees` + `/bn/fees`, ~30% less section padding (home 1440 EN: 7,884 → 6,754 px flags off, 9,875 → 8,731 on), couriers from config |
| WP-S2 | DONE | (this commit) | ruff + mypy (new modules); pytest test_site_public, test_site_directory (14), test_market_growth, test_product_events, test_market_deals | `GET /v1/public/site-config` (status map, couriers from their flags, fees from settings, plans from `plan_catalog()`, free-launch/billing, k ≥ 5 counts, 60 s cache); `GET /v1/public/market/creators`; `POST /v1/public/site-events` (text/plain beacon, no cookie, deduped per address hash/page/day, platform workspace); new event names + `SITE_FUNNEL_STEPS` |
| WP-S3 | DONE | (this commit) | tsc --noUnusedLocals, eslint (touched files); node tests site-public, market, terms, network, market-growth; build + screenshots 390/1440 BN/EN flags off/on (no x-overflow) | `/sell`, `/earn` (site page, `?ref` rides sign-up to the Studio), `/how-it-works`, `/explore` (GET filters, niche names from categories, verified marks); first-party beacon in `SiteShell` + `data-cta` on every role button; sitemap + hreflang + per-page metadata; `public/fonts/OFL.txt`. **Deferred:** `/deals` and `/@handle` restyle (data contracts untouched; still the V5 network look) |
| WP-S4 | TODO | | | `/signup?as=`, signup intent, creator open/allowlist/waitlist, login routing, persona switch |
| WP-S5 | TODO | | | `workspace_mode` + Seller Home + Business switch + plan upsell (web) |
| WP-S6 | TODO | | | Flutter: mode-driven tabs/More + Turn on card |
| WP-S7 | TODO | | | funnel events |
| WP-S8 | TODO | | | web tests, Flutter analyze, PR + CI |
| Release | TODO | | | operator's go only |

### WP-S1 measurements (local `next start`, mock API; 2026-12-10)
- LCP, Playwright slow-4G + 4x CPU, 390 px: EN 1.35 s, BN 2.15 s (flags off) / 2.11 s (on). CLS 0 in all three. LCP element: the hero paragraph.
- Home JS 138.5 KB gzip vs the 120 KB budget. The framework floor is ~128 KB (Next 16 + React 19 App Router runtime): `/ecomsbd-support`, which ships no client code of its own, already loads 135 KB. Site code is ~10 KB. Meeting 120 KB needs a non-React static page; operator decision.
- Fonts: EN 49 KB (Reddit Sans subsets), BN 129 KB (Noto Sans Bengali 400/700 subsets + Reddit Sans for Latin). Self-hosted, immutable cache.
- First paint was layout-bound, not network- or JS-bound: with JS off, layout took 5.6 s at 4x CPU on BN. Fixes: (1) dropped the size-adjusted `local()` fallback faces (~3 s of layout on their own; CLS stays 0 without them); (2) `content-visibility: auto` on below-the-fold sections. BN LCP went from 6.2–8.0 s to ~2.1 s.

## Operator actions waiting (things only Rabbi can do)
- [ ] Checkpoint 2: approve the home page or send changes.
- [ ] Decide the JS budget: accept ~138 KB (framework floor ~128 KB), or have the public pages served as static HTML outside the React runtime (large deviation).
- [ ] Local `apps/web/node_modules` has Next 16.4.2 while `package-lock.json` pins 16.4.6; `next build` stops once with a "known security vulnerability" notice for 16.4.2 and then builds on retry. Re-run `npm ci` in `apps/web` (local only; CI installs from the lock file).
- [ ] PR #94 (`v5/allowlist`, creator sign-up allowlist) is not on `main`; site-config's ALLOWLIST state and "sign up as creator (allowlisted test user)" need it. Merge #94 first, or let WP-S4 rebase `site/s0` on it.

## Decisions made during build (brief was silent)
- 2026-12-10 S3: `/deals` and `/@handle` keep the V5 network look in this branch; restyling them waits so sign-up routing, Seller Home and Flutter land first. Their data contracts are unchanged either way.
- 2026-12-10 S3: the site beacon sends only `landing_view` and `cta_click` (role, page code, locale) as `text/plain` to `POST /v1/public/site-events`; nothing is stored in the browser, which keeps the footer's "no third-party trackers" true.
- 2026-12-10 S2: production runs `FREE_LAUNCH_MODE=true`, so site-config reports `billing.free_launch` and the fee table says every shop has full access today and the monthly prices apply once paid plans open. Commission fees still follow the stored plan (`fee_bps_for` uses the real plan code), so the fee rows stay true.
- 2026-12-10 S2: couriers named on the site are those whose global switch is on (`steadfast/pathao/redx/carrybee_enabled`); without an answer none is named ("your courier"). The sample dashboard preview no longer shows RedX.
- 2026-12-10 S2: anonymous site events are stored in the platform workspace (`PLATFORM_TENANT_ID`); `product_events` is tenant-owned and the platform row is the one tenant that is no shop. `first_deal` = `first_listing`, `first_take` = a creator's `first_contract`.
- 2026-12-10 S2: `creator_signup` is OPEN or CLOSED on this branch; ALLOWLIST lights up when PR #94's `MARKET_CREATOR_SIGNUP_ALLOWLIST` is merged (read with `getattr`).
- 2026-12-10 S1b: status model. `GET /v1/public/site-config` adds `status` (feature → LIVE | EARLY_ACCESS | COMING_SOON) and `couriers`. The web takes the API's EARLY_ACCESS/COMING_SOON as given but shows LIVE only when the switches it also sent agree; without an answer a built feature is EARLY_ACCESS and only escrow and Facebook/Instagram/TikTok verified views are COMING_SOON.
- 2026-12-10 S1b: headline "Sell through creators, on terms you set." rather than "pay after delivery": DIRECT-Unprotected hires take an advance of up to 50% (V6 §2.7), so "after delivery" would be untrue for paid work.
- 2026-12-10 S1b: "Request access" on an EARLY_ACCESS seller feature links to `app.ecomsbd.com/signup?as=seller&next=/home?access=<feature>`; Seller Home records the request (WP-S4/S5).
- 2026-12-10 S1b: the old home files in `app/ecomsbd/` stay: `content.ts` and `store-links.tsx` still serve the legal and support pages, and `tests/site.test.mjs` still guards them. The new site has its own `tests/site-public.test.mjs`.
- 2026-12-10 S1b: the hero-fold Playwright check is `apps/web/tests/e2e/hero-fold.e2e.mjs` (node:test, run against a running site; `playwright` is not an app dependency, so it is not in `npm test` or CI).
- 2026-12-10 S0: URLs stay as they are (English at `/`, Bangla at `/bn`, brief: "keep /bn versions"); the copy is written Bangla-first.
- 2026-12-10 S0: no `frontend-design` skill is available in this session; the design follows the brief's rules.
- 2026-12-10 S1: fonts are WOFF2 subsets of the Flutter app's own TTFs (both SIL OFL 1.1); WP-S3 adds `public/fonts/OFL.txt` with the two copyright lines before release.
- 2026-12-10 S0: English display face = Reddit Sans (the app's product typeface) rather than a new font, so site and app read as one brand.

## Session log (newest first, one line each)
- 2026-12-10 S1b operator approved the home with five changes; hero, status model, /fees, spacing and courier facts done; fold check passes
- 2026-12-10 S1 home built (EN + BN, flags off/on); visual review fixed: invisible creator CTA text (`.site a` outranked `.btnDark`), squeezed flow-card rows, frame/tab alignment, empty deal-image strip, phone hire timeline; checkpoint 2 sent
- 2026-12-10 S0 plan written; branch `site/s0` from main a396ac7
