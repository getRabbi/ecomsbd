# Marketplace kill switches (V5 WP-M7.2)

Every V5 feature ships behind a flag that **defaults off** (spec §1.2). A flag
is a `feature_flags` row: `scope = 'GLOBAL'` for everyone, or
`scope = 'TENANT'` + `tenant_id` for one workspace; the operator flips it (the
spec forbids Claude from changing production flags). Flags are read per
request and per job run: turning one off takes effect on the next request,
without a deploy.

```sql
-- off for everyone (keeps the row and its history)
UPDATE feature_flags SET enabled = false, updated_at = now()
 WHERE key = 'market_public_enabled' AND scope = 'GLOBAL';
-- on for one pilot shop
INSERT INTO feature_flags (id, key, scope, tenant_id, enabled, rollout_percentage, payload)
VALUES (gen_random_uuid(), 'market_enabled', 'TENANT', '<shop id>', true, 100, '{}');
```

**What no flag stops, on purpose:** the accounting of orders already attributed
to a creator. `market.order_outcome` fans out whatever the flags say (ledger
decision WP-M0.4), so a commission that is owed still becomes EARNED, VOID or a
clawback. Turning flags off never strands money.

## Flags

| Flag | Scope | Off means | Turn off when |
|---|---|---|---|
| `market_enabled` | per shop | The shop's Creators section, market routes (`MARKET_DISABLED` 403) and market permissions disappear; no new listings, contracts or invites. Listings already live stay in the projections until the seller (or support) pauses or ends them. | One seller misbehaves or asks to stop |
| `market_public_enabled` | global | ecomsbd.com `/deals`, storefronts, seller pages, the public API, anonymous discovery events, `/go` (404: the web route sends the visitor to `/deals`), the landing form and the "share and earn" card | Abuse of the public network, a privacy leak on a public page, Worker requests near the free limit |
| `market_creator_signup_enabled` | global | Nobody can create a new creator workspace, except the user ids in `MARKET_CREATOR_SIGNUP_ALLOWLIST` (env, empty by default; empty it and restart to close them too) and waitlisted creators support approved on the admin Early access page (`/admin/early-access`; Decline closes one again, no restart); existing creators keep working | Fake creator sign-ups, pilot not ready for more creators |
| `market_landing_orders_enabled` | global | The one-screen order form on `/o/{slug}` answers 404; `/go` sends shoppers to WhatsApp / Messenger / the storefront instead | Spam orders reaching shops, Intake trouble |
| `market_ai_copilot_enabled` | global | AI listing copilot and content kit refuse; manual writing still works | LLM spend, bad suggestions |
| `market_smart_replies_enabled` | global | "Suggest replies" in deal chat disappears | LLM spend, a reply that leaked contact details |
| `market_embeddings_enabled` | global | No Cloudflare Workers AI calls; feeds use category vectors (degraded, not broken) | Neuron budget, provider outage |
| `market_learned_ranker_enabled` | global | Stage B never serves; the Bayesian Stage A ranks (locked decision M9) | Any doubt about a promoted head |
| `market_digest_enabled` | global | No morning digest, no new-match pushes, no seller to-dos | Push complaints, digest job too slow |
| `market_reviews_enabled` | global | Writing stops, for deals and hires: a review, a reply and a report are refused (`FEATURE_DISABLED`), and no review request is sent (`reviews_due`). Reading always works: stored reviews, ratings, the nightly reveal, and staff decisions on reported reviews stay | Review abuse |
| `market_today_enabled` | global, or per shop / creator (its own row wins: to stop the cards for everyone, turn the global row off **and** remove or turn off the single rows) | The rail of Today cards disappears from both homes and nobody posts, ends or reports a card (`FEATURE_DISABLED`). The five matches a day, "Videos that sold" and the rest of both homes go on. Stored cards still end after 24 hours and are still deleted (`market_today_cleanup`), and staff can still decide on them | Abusive cards, photo storage |
| `creator_intro_enabled` | global or per creator workspace | A creator's intro video (a YouTube link) disappears from every profile, and nobody adds or reports one (`FEATURE_DISABLED`). The creator can still remove theirs, and staff can still decide on them. The videos themselves stay on YouTube. A workspace's own setting wins over the global one, so switch those off too | Abusive videos, trouble with the YouTube player or its API |
| `market_disputes_enabled` | global | Opening a dispute and marking a statement "Not received" are refused (`FEATURE_DISABLED`); open disputes stay in the admin queue | Rarely: it takes away the creator's only way to contest a statement |
| `market_customer_share_enabled` | per shop (also needs the shop's `market_enabled` and `market_public_enabled`) | The `/c/` "Liked it? Share and earn" card disappears | A shop asks, abuse |
| `market_messenger_ref_enabled` | global | Messenger `ref` links are not attributed (codes and landing still are) | Meta path trouble |
| `market_escrow_enabled` | global | ESCROW deposits, wallets, sponsored-post money and the rail webhook refuse; DIRECT unaffected | Rail partner incident, reconciliation mismatch (`market_ledger_recon.md`) |

## Settings that act as switches (Northflank env, needs a restart)

| Setting | Effect |
|---|---|
| `MARKET_SETTLEMENT_MODE=DIRECT` | New shops settle DIRECT; ESCROW only with the partner |
| `PAYMENT_RAIL=none` | No rail: every ESCROW money call answers `MARKET_RAIL_UNAVAILABLE` |
| Staff panel, Withdrawals to send, "Pause all withdrawals" (`PAYMENT_RAIL=manual`) | No new withdrawal; those on the list stay and still have to be sent or sent back |
| `MARKET_LINK_HMAC_KEY` unset | `/go` and signed forwarding answer 503 (do not unset casually: every click stops) |
| `MARKET_IP_HASH_KEY` unset | The public API answers 503 |
| `MARKET_EMBED_DAILY_NEURON_BUDGET=0` | No embedding calls; category vectors |
| `MARKET_AI_DAILY_GLOBAL_CAP=0` | No marketplace LLM call for anyone today |
| `MARKET_PUSH_DAILY_CAP=0` | No marketplace push (in-app notices still written) |
| `DISCOVERY_NEG_SAMPLE_RATE` | Lower it (e.g. 0.02) to slow `discovery_samples` growth; the DB size guard halves it at 400 MB and stops sample writes at 450 MB by itself |
| `DISCOVERY_JOB_MAX_RSS_MB` | Discovery jobs and `market_retention_prune` stop between chunks once the job's own memory growth (over the worker's resident memory when the job started) passes it (default 200); the whole worker process stops jobs at 440 MB whatever this says |
| `MARKET_RETENTION_DRY_RUN=true` | `market_retention_prune` only counts and logs; nothing is deleted (the default until the operator has read one night's counts). The kill switch for retention |
| `MARKET_RETENTION_OUTBOX_DAYS` / `_CLICK_DAYS` / `_COUNTER_DAYS` / `_NOTIFICATION_DAYS` / `_INTERACTION_DAYS` | Retention periods (30 / 35 / 180 / 90 / 180 days; clicks ≥ 31, counters ≥ 91). Raise one to keep more of that table |
| `MARKET_RETENTION_BATCH_ROWS` / `MARKET_RETENTION_TIME_BUDGET_SECONDS` | Rows per delete (≤ 5,000) and the run's time budget (≤ 900 s) |
| `DISCOVERY_DB_ALERT_HORIZON_DAYS` | The size guard alerts when the measured growth reaches 450 MB sooner than this (90) |
| `TRUSTED_PROXY_HOPS` | Proxies that append to `X-Forwarded-For` (default 1: the rightmost entry; never the leftmost). Per-visitor public limits key on it; landing orders key on the web Worker's signed address instead |
| `ORIGIN_AUTH_SECRET` | Trusted-origin mode: requests carrying `X-Origin-Auth` equal to it (set by the Cloudflare Transform Rule on `api.ecomsbd.com`) take the address from `CF-Connecting-IP`; others keep the `TRUSTED_PROXY_HOPS` rule. Empty = off; emptying it (or disabling the rule) is the switch. `CLIENT_IP_CLOUDFLARE.md` |

## Order of switching off in an incident

1. The narrowest flag that stops the harm (one shop's `market_enabled`, or one
   feature flag).
2. `market_public_enabled` if anything public is wrong: the workspaces keep
   working, the outside world sees nothing.
3. `market_creator_signup_enabled` to stop new creators.
4. Never turn off the money paths (`market_disputes_enabled`, statements) while
   money is in flight; never delete rows by hand: every money table is
   append-only, and retention (`market_retention_prune`) never touches them.

## Verification after a switch
- The feature's endpoint answers its "off" status (404 / 403 / refused) from a
  test account.
- The job behind it logs `skipped` on its next run where it has one
  (`market_digest`, `discovery_new_matches`).
