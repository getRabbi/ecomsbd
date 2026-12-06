# V5 marketplace: security, abuse and privacy review (WP-M7.2)

Date: 2026-12-06 · Branch `v5/m7` · Reviewer: Claude Code (code review, not a
penetration test). Scope: every route a visitor can reach without a session,
the money and identity edges between sellers and creators, and what happens to
a creator's data on export and deletion. Findings marked **fixed** changed in
this WP with a test; **operator** needs a decision or a check on staging.

## 1. Public endpoints

| Endpoint | Gate | Limit | Abuse handling |
|---|---|---|---|
| `GET /v1/public/market/*` (deals, deal, storefront, seller page, categories) | `market_public_enabled` (404), `MARKET_IP_HASH_KEY` (503) | 120/min per HMAC of the visitor address | Projection tables only, whitelisted columns (test), bands not counts, `k = 5`; offsets capped at 960; `Cache-Control: public, s-maxage=60` |
| `POST /v1/public/market/go/{code}` | flag, both keys | 60/min per visitor (daily-salted hash) | HMAC `X-Market-Signature` over `go.{code}.{body}` with a ±300 s timestamp; bot user agents marked `is_bot`; `CLICK_FLOOD` integrity rule hourly; a click alone never pays (commission needs a delivered order) |
| `POST /v1/public/market/landing-orders` | flag + `market_landing_orders_enabled` | 5/hour per visitor, counted **before** the honeypot | Honeypot `hp` answers like a success and keeps nothing; BD mobile and district validated; ≤ 5 lines × 20 units; listing must be ACTIVE, link code must belong to an ACTIVE contract on that listing; the order enters Intake as a draft the seller reviews (decision M14) |
| `POST /v1/public/discovery/events` | the public guard | 120 batches/min, ≤ 20 events, 4 types | Dedupe by client event id; buffer capped at 200,000 |
| `POST /v1/webhooks/payment-rails/{rail}/{token}` | `market_escrow_enabled` | — | Refuses all while the secret or path token is unset; constant-time token compare; HMAC `X-Rail-Signature` with timestamp; 64 KB body cap |
| `/c/{token}` share card | per shop `market_customer_share_enabled` + `market_enabled` + public | as `/c/` | Shows the shop's live deal only; no customer data on the card |

### Findings

1. **Fixed — every browser call shared one rate-limit bucket.** The public
   guard keyed on `request.client.host`. The API runs behind Northflank's
   ingress with uvicorn's default `--forwarded-allow-ips` (127.0.0.1), so that
   is the proxy's address: all landing-form posts and anonymous feed events,
   platform-wide, shared one bucket (five landing orders an hour for the whole
   network once `market_landing_orders_enabled` is on). `client_address` now
   uses the API-wide `client_ip` (the `X-Forwarded-For` first hop, as the V4
   OTP limits do), after the web's signed forward.
   **Operator check (staging):** send two honeypot landing posts with different
   `X-Forwarded-For` values from one machine (`python -m app.capacity.load
   --scenarios landing` without the HMAC key shows the 429s). If the ingress
   passes a client-supplied `X-Forwarded-For` through unchanged, the limit can be
   dodged by rotating that header; then set `FORWARDED_ALLOW_IPS` to the
   ingress range and read the last hop instead. The honeypot, phone validation
   and the seller's review of every draft still stand in front of spam.
   **Follow-up D3 (2026-12-06, operator decision), fixed in code:** the API no
   longer trusts how a proxy handles the header. `client_ip` is the
   `X-Forwarded-For` entry the nearest trusted proxy appended
   (`TRUSTED_PROXY_HOPS` from the right, default 1), never the leftmost; a
   spoofed header cannot buy a new bucket (test). Landing orders take only the
   web Worker's signed post: the form posts to `ecomsbd.com/o/{slug}/order`,
   which signs the body with `MARKET_LINK_HMAC_KEY` and puts `CF-Connecting-IP`
   inside it; the API refuses unsigned posts (403) and limits per signed
   address. Remaining check: with the API behind Cloudflare → Northflank, if
   Northflank appends the Cloudflare edge address, the rightmost entry is an
   edge (safe, but visitors on one edge share the OTP / login / public limits);
   then set `TRUSTED_PROXY_HOPS=2` after confirming that every hop appends.
   **Before merge (2026-12-06): trusted-origin mode.** A Cloudflare Transform
   Rule on `api.ecomsbd.com` adds `X-Origin-Auth: <ORIGIN_AUTH_SECRET>`; a
   request whose header matches (constant-time compare) takes the address from
   `CF-Connecting-IP`, so visitors on one edge get separate limits; without the
   header a `CF-Connecting-IP` is ignored (a direct origin call cannot forge
   it). The middleware strips the header before the app and the Sentry
   scrubber redacts it. Off while the secret is empty
   (`docs/runbooks/CLIENT_IP_CLOUDFLARE.md`; tests).
2. **Fixed — anonymous events could steer the ranking.** Anonymous public-page
   impressions and opens were added to a listing's `all` counters, which the
   nightly posteriors and Trending read. A script could inflate a listing's
   open rate or deflate a rival's. They now count on the `public` surface only
   and never move the live listing deltas (spec §4.3: anonymous events "only
   feed aggregate counters"). Money was never affected (decision M8).
3. **Fixed — Worker requests.** Deal-card links prefetched every visible card
   (up to 24 Worker requests per page view on the free plan). The public
   network's links no longer prefetch (web test).
4. **Operator — `/go` on the Vercel fallback.** The web route takes the visitor
   address from `cf-connecting-ip`, else the rightmost `x-forwarded-for` entry
   (D3; never the leftmost). On Cloudflare (the
   live host) Cloudflare sets `cf-connecting-ip`; on the Vercel fallback a
   visitor could send their own `cf-connecting-ip` and spread clicks over fake
   addresses, getting around the per-visitor `/go` limit. Clicks do not pay and
   `CLICK_FLOOD` flags floods per contract; keep public traffic on Cloudflare.
5. **Noted — signed forward replay window.** A captured
   `X-Market-Client-Signature` is valid for 300 s. It only travels from the
   Worker to the API over TLS; acceptable.

## 2. Identity and money edges

- **Self-dealing:** a seller and a creator workspace with a common owner cannot
  contract (`MARKET_SELF_DEAL`, M16); a referral from a workspace that shares an
  owner records nothing (`app/creators/referrals.py`).
- **Pre-contract contact masking:** phones (Bangla digits, spacing, +88),
  bKash/Nagad numbers, emails, wa.me / m.me / t.me links (tests). Smart replies
  are masked the same way and never sent without the person's tap.
- **ML never moves money:** commissions change only through the deterministic
  state machine; integrity holds carry reason codes (ADR 0008).
- **AI spend:** per-shop monthly cap (`MARKET_AI_MONTHLY_SHOP_CAP`) and a daily
  platform cap (`MARKET_AI_DAILY_GLOBAL_CAP`); customer- and seller-written
  text only fills strict schemas.
- **Invites:** 10 per creator per day across sellers, 20 auto-invites per
  listing per day.
- **Cross-tenant reads:** only inside `allow_cross_tenant(reason)` /
  `system_session(reason)`; party rows guarded by `PartyOwned` (ADR 0007).

## 3. Privacy

| Right | Seller workspace | Creator workspace |
|---|---|---|
| See what the other side sees | Creators never see customer name, phone or address; sellers never see payout details beyond their own DIRECT statements | — |
| Export | Orders, customers, products, payouts, reconciliation, profit (`csv_export`) | **New:** `CREATOR_EARNINGS` (commissions as the Studio shows them, no platform fee, no customer data) and `CREATOR_DEALS` (contracts, shop, links, promo code), on any plan; each workspace kind gets only its own datasets |
| Delete (after the 14-day grace period) | as V4, **plus** live listings ended and their public pages removed, open contracts ended, public seller page and WhatsApp/Messenger contacts removed, text of its market messages and reviews erased | **New:** open contracts ended (links and codes stop counting), handle, name, bio, photo, audience, payout number erased, channels and handle redirects deleted, storefront removed, follows deleted, feed behaviour (samples, interactions, interest and profile vectors) deleted, text of its messages and reviews erased |
| Kept after deletion | Ledger, receivables, payouts, profit | Commissions, statements, market ledger, disputes, review stars (records of money; they balance and point at "Deleted creator …") |

`GET /v1/account/privacy` lists the marketplace lines for a creator workspace
and for a shop using the marketplace.

Pending legal review (not legal advice): `docs/legal/V5_PRIVACY_ADDENDUM_DRAFT.md`
and `docs/legal/V5_CREATOR_TERMS_DRAFT.md` (EN/BN).

## 4. Open items for the operator
- Trusted-origin mode (finding 1): set `ORIGIN_AUTH_SECRET` on `ecomsbd-api`,
  then the Cloudflare Transform Rule (`docs/runbooks/CLIENT_IP_CLOUDFLARE.md`).
- The staging check in finding 1, now only to choose `TRUSTED_PROXY_HOPS`
  (send a request with `X-Forwarded-For: 192.0.2.1` and see whether the API's
  rightmost entry is the caller or a Cloudflare edge).
- Keep the public network on the Cloudflare Worker (finding 4).
- Legal review of both drafts before `market_creator_signup_enabled` opens to
  the public (pilot creators can sign the current summary terms).
