# Runbook: marketplace outbox topics and webhooks (V5 WP-M7.2)

Every marketplace side effect leaves through the outbox (invariant: one handler
per topic, registered in `app/market/jobs.py` or `app/discovery/jobs.py`). The
dispatcher retries with backoff and parks an event `DEAD` after its last
attempt; nothing is acknowledged unprocessed.

| Topic | Producer | Handler does | If it stops |
|---|---|---|---|
| `market.order_outcome` | `app/market/hooks.py` fan-out of order/consignment changes for attributed orders | `on_order_outcome`: commission state machine (EARNED, VOID, clawback) | Commissions stay PENDING; creators' earnings lag. Money is not lost: replay applies the outcome once (dedupe `mkt:{order}:{consignment}:{status}`) |
| `market.listing.changed` | listing publish/pause/end/terms | `on_listing_changed`: public projection, embedding request, new-match queue | Public page stale until the 02:15 `market_projection_sync` |
| `market.public_profile.changed` | creator profile, seller page | `on_public_profile_changed`: storefront / seller page projection | Same as above |
| `market.contract.changed` | take, approve, pause, end, first click, terms | `on_contract_changed`: notifications, projections, seller webhooks `market.contract.*` | The other side is not told; webhooks late |
| `market.message.created` | deal chat | `on_message_created`: push/in-app to the recipient (never the text) | Messages still arrive in the inbox; only the alert is missing |
| `market.commission.changed` | every commission transition | `on_commission_changed`: earning notices, webhooks `market.order.attributed` / `market.commission.*`, discovery server events, funnel | Notices and webhooks late; balances are right (they read the commission rows) |
| `market.statement.changed` | DIRECT statements, fee invoices, ESCROW wallet/payout | `on_statement_changed`: notices | Notices late |
| `market.dispute.changed` | disputes | `on_dispute_changed`: tells the other side | The other side misses the 72 h window: extend it in the admin console |
| `market.review.changed` | a review of a deal or hire written, answered, or shown by the nightly job because its window closed | `on_review_changed`: tells the other side (never the stars or the text); one key per piece of news | Notices late or missing; the reviews themselves are readable |
| `market.creator.level_changed` | nightly stats | `on_level_changed`: level-up notice | Notice missing; the level itself is stored |
| `discovery.embed_requested` | listing/profile change | queues the embedding (`discovery_embed`) | Feeds use category vectors (degraded, not broken) |

Webhooks:

* **Inbound** `POST /v1/webhooks/payment-rails/{rail}/{token}` (ESCROW only):
  refused while `PAYMENT_RAIL_WEBHOOK_SECRET` or the path token is unset, HMAC
  `X-Rail-Signature` with a timestamp window, body size capped. See
  `market_ledger_recon.md` for a missing or doubled notice.
* **Outbound** seller webhooks `market.contract.started|ended`,
  `market.order.attributed`, `market.commission.earned|released|voided`
  (`app/public_api/webhooks.py`, `docs/PUBLIC_API.md`): delivery and backlog as
  in `WEBHOOK_BACKLOG.md`.

## Detection
- `outbox_dead_letters` above zero in `GET /v1/admin/ops/counts`; then
  `SELECT topic, status, count(*) FROM outbox_events WHERE topic LIKE 'market.%'
  AND status IN ('PENDING','FAILED','DEAD') GROUP BY 1, 2`.
- Worker log `outbox.handle` durations per `topic` (`log_duration`), and
  `outbox topic has no handler yet` (must never appear for a `market.*` topic).
- A seller's webhook endpoint reports gaps (they can re-list from the API).

## Containment
- A handler that fails on every event: turn off the flag of the feature behind
  it (kill switch list: `MARKET_KILL_SWITCHES.md`). For `market.order_outcome`
  do **not** turn `market_enabled` off to stop it: the fan-out ignores the flag
  on purpose (an attributed order must still settle), so fix and replay.
- A flood (backlog growing): the dispatcher is chunked; the worker keeps up
  unless a handler is slow. Check `discovery.embed_requested` first (it is the
  only one that calls a provider).

## Flag
Per feature (see the kill switch list). The topics themselves have no flag.

## Recovery
Fix the cause, then replay the `DEAD` rows of that topic one by one with the
`retry_outbox_event` admin repair (as in `WEBHOOK_BACKLOG.md`). Every
handler is idempotent: commission transitions and ledger entries carry unique
business keys, notifications a dedupe key, projections are rewrites.

## Verification
- Backlog for `market.*` back to near zero within a few minutes.
- For `market.order_outcome`: the affected commissions moved (`SELECT state,
  count(*) FROM market_commissions GROUP BY state` before and after).

## Growth
Processed (`DONE`) outbox rows are never deleted today. WP-M7.1's projection
puts V5 topics at about 6,000 rows (≈ 5 MB) a day at 1,000 daily active
creators. Pruning `DONE` rows older than 30 days is a lever waiting for the
operator's decision (ledger, "Load and budget results").
