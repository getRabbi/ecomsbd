# Runbook: `reviews_due` (ratings and reviews, V5 spec §3.12, V6 §2.10.9)

Daily at 11:00 BDT (`cron(hour=5, minute=0)` UTC, timeout 20 min,
`app/reviews/notify.py`). Asks for the reviews of finished deals and hires. A side is asked
at most three times per job, only while it has not written: when the window opens, on day 3
and on day 11 (Dhaka calendar days; the window is 14 days). Only the newest step is sent,
and only if it became due today or yesterday.

Not from this job: the first request for a settled hire is the ending of its `HIRE_SETTLED`
notice, and "the other side reviewed" comes from `market.review.changed` and takes the place
of day 3. Kinds `MARKET_DEAL_UPDATE` and `HIRE_UPDATE`, with their quiet hours, preferences
and daily push cap. Keys: `review-ask:{DEAL|HIRE}:{id}:{side}:{step}`.

## Detection
Worker log `reviews due` (`deals`, `hires` = new notices, the job budget). Complaints of
repeats: two notices with one `review-ask` key in `notifications` (should be impossible).
`skipped` in the report: `market_reviews_enabled off`, or `locked` (a run is going on).

## Containment
Turn `market_reviews_enabled` off: no more requests, and nobody can write, reply or report.
Reading goes on. News about reviews that exist (both are in, shown, a reply) still goes out.

## Flag
`market_reviews_enabled` (global).

## Recovery
Run it again: a request that was sent is passed over by its key. After one missed day the
next run makes up for it. After more, those steps are not sent late; the later ones are, and
the review stays in "Reviews to write" until its window closes. So switching the flag on
starts no backlog.

## Verification
`SELECT payload->'params'->>'event', count(*) FROM notifications WHERE dedupe_key LIKE
'review-ask:%' AND business_date = current_date GROUP BY 1`.
