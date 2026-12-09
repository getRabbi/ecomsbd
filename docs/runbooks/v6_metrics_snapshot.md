# Runbook: `metrics_snapshot` (V6 WP-H3.3)

Every 30 minutes (minutes 11/41, timeout 10 min). Reads the posts whose
`next_reading_at` is due (live check +1 h, days 1-7, the settle day, the recheck),
50 ids a YouTube unit from the `snapshots` share (3,000 a day: up to 150,000 readings),
and appends one `metric_snapshots` row each (V6 invariant 4: never edited). A missing
post starts its 24 h fix window; gone for good → removed (a MEASURING hire goes to a
dispute). Runs whatever the flags say.

## Detection
Worker log of the job's counts (`read`, `missing`, `back`, `removed`, `waiting`).
`waiting` > 0 run after run: the platform is unavailable or the share is used up
(warning `snapshots: quota exhausted`, the `SOCIAL_QUOTA_70` alert first).

## Containment
Readings are never estimated: a post not read waits for the next run, and settlement
waits for a reading (`hires_settle`). If the share is exhausted daily, see the
projection (`python -m app.capacity.hires --live N`) and `v6_adapter_youtube.md`.

## Flag
The platform flags (`social_youtube_enabled`, …). `hire_cpm_enabled` off stops new
CPM hires; readings of running ones go on.

## Recovery
Re-run: each post is read at most once per due slot (`next_reading_at` moves on).

## Verification
`SELECT count(*) FROM hire_deliverables WHERE state = 'LIVE' AND next_reading_at < now() - interval '2 hours'`
is 0 outside a known outage.
