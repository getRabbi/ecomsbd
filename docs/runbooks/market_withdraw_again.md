# Runbook: `market_withdraw_again` (Creator Studio final)

Three times a day (10:05, 14:05 and 18:05 in Dhaka), and only while creators have a
balance here (`market_escrow_enabled` on and a payment rail set): creators whose days
since their last paid withdrawal are over, and whose balance is at least the minimum,
get one notice, "You can withdraw again".

It moves no money. It reads the same state the Withdraw button shows, so it stays
quiet for anyone the button would refuse, and for everybody while staff has paused
new withdrawals.

## Detection
`GET /v1/market/money/summary` says `READY` for a creator who got no notice by the
evening of that day.

## Containment
A creator can switch the notice off under Settings, "Tell me when". Turning
`market_escrow_enabled` off stops the job with every other balance screen.

## Flag
`market_escrow_enabled`. None of its own.

## Recovery
Run it again: one paid withdrawal gives one notice (`mkt-money:WITHDRAW_AGAIN:<id>`),
so nobody hears it twice. It looks 60 days back.

## Verification
`{"told": n}` in the job's log, and at most one notice for each paid withdrawal.
