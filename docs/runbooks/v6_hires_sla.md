# Runbook: `hires_sla` (V6 WP-H2.3, H3.1)

Every 15 minutes (minutes 4/19/34/49, timeout 5 min). In three system sessions:
`HireService.run_due` (offers not answered by `respond_by` → EXPIRED, unpaid hires past
`fund_by` → EXPIRED with their DUE milestones voided, the draft reminder 24 h before
`draft_due_at`), `DeliverableService.run_due` (drafts not reviewed in 72 h → approved,
posts not confirmed by the seller in 72 h → confirmed, API live checks 1 h after
publishing, unfixed posts → dispute after `HIRE_LIVE_FIX_HOURS`, publish reminders,
late flags) and `campaigns_due` (a campaign's intake end: swarm pools refunded, phase
changes, counters and bids that ran out). Bounded batches of 500 with `SKIP LOCKED`.

## Detection
Worker log `hires sla` with the counts. A count that stays high every run (the same
offers expiring) means a run fails half way: look for the exception in Sentry.

## Containment
None needed: the job only applies timers both sides agreed to. It runs **whatever the
flags say**: switching hires off must not strand money in a funded hire.

## Flag
None of its own. `hire_enabled` off stops new work; the timers of work under way go on.

## Recovery
Re-run by hand (`await hires_sla()` in a worker shell): every step checks the row's
state, so a second run changes nothing. A hire expired by mistake cannot be revived:
the seller makes a new offer.

## Verification
`SELECT count(*) FROM hires WHERE state = 'OFFERED' AND respond_by < now() - interval '30 minutes'`
is 0.
