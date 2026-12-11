# WP "Two personas, one key" build ledger
Brief: operator message 2026-12-11 (Part A housekeeping, Part B WP "Two personas, one key") · Rules: V4 §1.6 + the operator's hard rules · Branch: `app/personas` (from main `65e49f3`)

Operator rules for this WP: decisions in the brief are final; deviations are logged under "Decisions" below. No production credentials, admin APIs or DB writes without asking in chat (the brief itself authorizes A1, the A2 report and the B7 release steps). Per WP only its own tests + lint/typecheck; full web tests and Flutter analyze once; CI green. Every new test account is marked `is_test`; flags otherwise unchanged. "sita fashion" is approved ONLY after asking the operator in chat.

## Now
- **A2 (24 h Workers report) is due after 2026-12-11 22:14 UTC.** Part B was ready before then, so per the brief Part B ships alone and A2 stays here: run `cf_cpu.py 2026-12-10T22:14:00Z 2026-12-11T22:14:00Z` (app Worker 1102 count, p50, p99). Zero 1102s → step 2.5 as a small PR (branch `web/site-2.5`, cb6d4e3) in the next release; any 1102 → report, no 2.5.
- **Approve "sita fashion"**: waits for the operator's word in chat (B7).

## Plan
1. **B2 gating (backend)**: migration `a69001` adds `tenants.network_status` NONE → REQUESTED → APPROVED / DECLINED (+ requested/decided times, who, reason, note, `network_invited_by`) and moves today's state into it (sellers with a tenant `market_enabled` row → APPROVED; sellers with early-access rows → REQUESTED; creators approved on the waitlist or with a tenant `hire_enabled` row → APPROVED; declined → DECLINED; other creators → REQUESTED; projections of non-approved creators removed). Approval writes the workspace's own flag rows (sellers: `market_enabled`, `hire_enabled`, `creator_explore_enabled`; creators: `hire_enabled`, `creator_explore_enabled`), so every V5/V6 route keeps its check; global flags stay kill switches.
2. **Browse before approval**: Explore, full profiles (`GET /v1/network/creators/{handle}`), shortlists, the Founding rail and Brands need no approval; the global `creator_explore_enabled` row off closes browsing. Creators build profile, rate card, media kit, channels and read Opportunities while REQUESTED; taking or applying to deals, accepting invites, threads, offers and bids wait for approval.
3. **One admin queue** `GET /v1/admin/access-requests` (kind, status, checklist complete, min channels, invited) + approve / decline (reason required to decline; `admin.pilot_manage`; audited `admin.network_access_decided`; email + in-app notice; no restart). Legacy waitlist rows without a Studio show as source "waitlist" and are decided on `/admin/early-access`. Web page `/admin/access-requests`.
4. **Creator sign-up always makes a Studio** (REQUESTED unless open sign-up, the allowlist (read once, this release only) or an approved waitlist row). Shop invite links (`/studio?invite=`, HMAC) mark the creator invited and put them first in the queue.
5. **B4 privacy**: unapproved creators never projected; test creators shown to test shops only; public pages carry no rate-card packages or availability (the "from" price stays); creators hide followers / median views from public pages (`PUT /v1/network/public-stats`); contacts stay masked.
6. **B5 events** (first-party, outside the shop funnel): `network_access_requested{kind}`, `network_access_approved{kind}`, `explore_profile_viewed`, `shortlist_saved`, `invite_link_created`, `invited_creator_signed_up`, `profile_strength{bucket}`.
7. **B1/B3 web**: seller Network nav (Home · Explore creators · Deals · Campaigns · Hires · Messages · Money · Operations (Orders, Courier) · Settings) shown before approval, with honest empty states + "Request network access"; Creator Studio shell (own name, violet accent from tokens; Home · Opportunities · Brands · My work · Messages · Earnings · Profile · Settings); avatar menu (switch, "Create a creator profile", "Open a shop"); Explore channel cards + Founding rail + invite panel; in-app creator profile (header, stats with sources, five tabs, sticky Save / Invite / Hire / Message); Brands + shop profile; Creator Home (approval checklist, strength meter, earnings, matched opportunities); Network Home request card.
8. **Flutter**: creator tabs Home · Opportunities · My work · Earnings · Profile (Messages and Brands from Home); approval banner; a Network-mode shop's Home asks for access; `AccountProfile.networkStatus`.
9. B6 walks, CI, B7 release.

## Status
- Backend: done (commits 996cf30, 374f3ed).
- Web: done (bcced94).
- Flutter: done (114c286, CRLF kept on home_screen.dart in a follow-up commit).
- B6 walks: see "B6 walks" below.
- A1: done 2026-12-11 08:10 UTC — Northflank `ecomsbd-api` disabledCI=false (auto-build ON), `ecomsbd-worker` follows its builds; `https://api.ecomsbd.com/health/ready` and `/health/live` 200. No change was needed.
- A2: not yet due (see "Now").

## Decisions (deviations and choices where the brief was silent)
1. **Browsing kill switch**: only the global `creator_explore_enabled` row, when present and off, closes browsing. With no row (prod has none), every signed-in seller and creator can browse without approval. Other global-only flags (`hire_direct`, `hire_campaigns`, `hire_swarm`, `market_public`, `social_*`) keep their meaning (absent = off), so in prod an approved shop still meets "not open yet" on Hire until the operator turns those globals on. The UI says so ("Not open yet") instead of pretending. Flags were not changed.
2. **Approval = the workspace's own flag rows**, so V5/V6 route checks are unchanged; `network_status` is the review state plus the creator projection gate. Declining after an approval turns those rows off.
3. **Creator sign-up is always open.** A new Studio starts APPROVED when global creator sign-up is on (open sign-up = no review), the user is on the env allowlist (read once, at creation; remove next release) or their waitlist request was approved; DECLINED when their waitlist request was declined; otherwise REQUESTED. Tests that asserted a 403 on creator sign-up were updated to the new spec: `test_market_supply` (2), `test_pilot_prep` (2), `test_social_channels` (a creator connects channels before approval), `test_market_growth` (network events are outside every funnel). Web `signup.test.mjs` (no waitlist screen) and the nav tests were updated the same way.
4. **Creator acting gate** (B2 "cannot apply, bid, take deals, message"): routes refuse only REQUESTED / DECLINED Studios (`creator_waiting`), so a workspace from before this WP with status NONE keeps working. V6 bids answer `HIRE_DISABLED`, V5 take/apply/accept/threads/messages/offers `MARKET_DISABLED`.
5. **Opportunities are browsable before approval** (`/opportunities` read routes use `building=True`); the global `hire_campaigns_enabled` switch still rules.
6. **Test creators** are visible only to test shops (Explore, the in-app profile, Brands, the Founding rail).
7. **Public pages** drop rate-card packages and availability; the "from" price stays public. The in-app Hire page reads the signed-in profile (`/network/creators/{handle}`), because `/public/creators/{handle}` no longer carries packages. The public Rates tab says "Packages and availability show to signed-in shops."
8. **Notices** reuse the HIRE_UPDATE notification kind with new templates (NETWORK_APPROVED / NETWORK_DECLINED, EN + BN): no new NotificationKind.
9. **Legacy waitlist rows** for people without a Studio appear in the one queue as source "waitlist" and are decided on `/admin/early-access` (unchanged).
10. **Seller listed permissions are unchanged** (market permissions listed only once the market is on), so the team screen and FULL shops do not change; the Network nav items name no permission.
11. **Creator "Settings"** in the Studio nav is a Settings group holding Team (a creator has no shop settings).
12. **"View as seller"** opens the public page once the Studio is approved (before that it reads "Public preview · After approval"); the seller-only in-app profile is not served to creators.
13. **"Message" before a deal or hire** opens Messages (threads exist only for a deal or a hire); "Invite to deal" opens the shop's invite form pre-filled with the handle.
14. **Avatar menu**: the header's Seller | Creator buttons moved into the avatar menu (B1). FULL shops keep their navigation and header; the avatar menu gains "Create a creator profile" (B1 requires it for every seller without a Studio).
15. Web route for the in-app profile is `/creators/profile?handle=` and Brands is `/studio/brands?shop=` (query parameters, no new dynamic routes for the static shell pages).
16. New ledger file (this one) so the open PR #115 (PROGRESS_SITE.md) does not conflict.

## Tests run (targeted only)
- Backend (repo root, `-p no:cacheprovider`): `test_network_access.py` (new, 6), then `test_creator_explore`, `test_channel_profile`, `test_pilot_prep`, `test_site_account`, `test_tenant_kind`, `test_product_events`, `test_migrations`, `test_social_channels`, `test_v6_naming`, `test_site_public` (108 passed, 2 skipped after the spec updates), `test_market_supply`, `test_market_growth`, `test_hire_foundations`, `test_site_directory`, `test_tenant_isolation`, `test_admin`, `test_market_foundations` (184 passed after the spec updates). `ruff check` / `ruff format --check` / mypy on changed modules clean.
- Web: `tsc --noEmit` clean; eslint on changed files clean (one `<img>` warning, as elsewhere); `personas`, `seller-home`, `market`, `shell`, `app-shells`, `workspace-kind`, `signup`, `admin`, `parity`, `hire-profile` tests pass.
- Flutter: `flutter analyze --no-pub` clean; `dart format` clean; `market_shell_test` (36), plus `auth_test`, `analytics_screens_test`, `discovery_screens_test`, `hire_intel_test`, `market_deals_screens_test`, `market_money_screens_test` pass.

## B6 walks
(filled in below after the local run)

## Session log (newest first, one line each)
- 2026-12-11: backend, web and Flutter slices committed; A1 confirmed; A2 not yet due.
