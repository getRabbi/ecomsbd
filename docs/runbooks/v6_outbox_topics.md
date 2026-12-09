# Runbook: V6 outbox topics and webhooks (WP-H6.4)

Every V6 side effect leaves through the outbox; one handler per topic, registered in
`app/hires/jobs.py` (imported by `app/hires/events.py`, so no process can queue a V6 event
it cannot handle). Payloads carry ids and an event name, never names, amounts or text.

| Topic | Producer | Handler does | If it stops |
|---|---|---|---|
| `hire_campaign.changed` | support approves or rejects a held campaign; unfilled swarm slots refunded | notices to the shop; webhooks `hire.campaign.approved`, `hire.campaign.rejected` | The shop is not told; the campaign state itself is right |
| `hire_bid.changed` | bids received, countered, declined, closed; invites | notices to the other side; discovery signals (bid, apply, invite, decline); webhook `hire.bid.received` | Notices and counters late; bids are right |
| `hire.changed` | every hire step (offer to settlement, reviews, result cards, disputes); expired social connections | notices to the right side; discovery signals (offer, hire, decline); webhooks `hire.started`, `hire.post.live`, `hire.settled`, `hire.ended`, `hire.disputed`, `hire.dispute_resolved` | Notices and webhooks late; money and states are right (they are rows, not events) |

The dispatcher retries with backoff and parks an event `DEAD` after its last attempt.
Signals are counted once per outbox event (`disc:srv:{event id}`), webhooks once per
endpoint (`uuid5(event id, topic)`), notices once per side (`hire-n:{event id}:{side}`):
a replay is safe.

Outbound webhooks to the shop's endpoints: `docs/PUBLIC_API.md` (topics and `data`),
delivery and backlog as `WEBHOOK_BACKLOG.md`.
