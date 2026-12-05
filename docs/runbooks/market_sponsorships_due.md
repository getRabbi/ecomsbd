# Runbook: `market_sponsorships_due` (V5 WP-M6.4)

Every 15 minutes (minutes 9, 24, 39, 54). Sponsored posts are ESCROW only: the
seller's offer moved the fee + platform fee from `SELLER_WALLET` to
`SELLER_RESERVE`. In bounded batches (500 per step) the job:

- closes OFFERED sponsorships whose offer is 14 days old (`EXPIRED`): the
  reserve goes back to the seller's wallet (`sponsor-unreserve:{id}`);
- refunds FUNDED sponsorships whose post is past its due date (`POST_MISSED`);
- approves POST_SUBMITTED sponsorships the seller did not answer in 3 days
  (`AUTO_APPROVED`): `sponsor-release:{id}` pays the creator's net to
  `CREATOR_AVAILABLE`, TDS and the platform fee to the platform.

DISPUTED sponsorships are never touched: mediation decides them
(`POST /v1/admin/market/disputes/{id}/resolve`; PARTIAL needs
`CREDIT_CREATOR` + the creator's share of the fee).

## Detection
Worker log `market sponsorships due` with `expired`, `post_missed`,
`auto_approved` counts. `market_ledger_invariants` stays green (every entry
balanced, no account below zero).

## Containment
`market_escrow_enabled` off stops new sponsored offers only: money already
reserved still settles here (the flag gates new deals, not accounting).

## Recovery
Each money move has one business key per sponsorship, so a re-run posts
nothing twice, and a row that moved on is skipped by its state check
(`FOR UPDATE SKIP LOCKED`). A RELEASED sponsorship is final: there is no
clawback tool for a sponsored fee yet (a dispute holds only FUNDED or
POST_SUBMITTED money), so a seller who objects must open the `CONTENT_BREACH`
dispute within the 3-day review window.

## Verification
```sql
select state, count(*) from market_sponsorships
where (state = 'OFFERED' and offer_expires_at < now() - interval '1 hour')
   or (state = 'FUNDED' and post_due_at < now() - interval '1 hour')
   or (state = 'POST_SUBMITTED' and review_due_at < now() - interval '1 hour')
group by state;  -- expect no rows
```
