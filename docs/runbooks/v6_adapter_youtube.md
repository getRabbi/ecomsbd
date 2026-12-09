# Runbook: YouTube adapter (`app/social/youtube.py`, V6 WP-H1.1)

Public Data API v3 with the server key `YOUTUBE_API_KEY`: `videos.list`, `channels.list`,
`playlistItems.list` (1 unit each, 50 ids a call). Budget (spec §1.4):
`YOUTUBE_DAILY_UNIT_BUDGET` (default 5,000 of Google's 10,000) split `snapshots` 3,000 /
`portfolio` 2,000, counted in Redis per Dhaka day; one ERROR alert a day per share at 70 %.
A unit is taken before each call; an empty share raises `SOCIAL_QUOTA_EXHAUSTED` and the
reading waits. Redis down → no unmetered calls (`QUOTA_COUNTER_DOWN`).

**Status:** BLOCKED: YOUTUBE_API_KEY_REQUIRED (operator: Google Cloud project, API key
restricted to the YouTube Data API and the server, in the secret group).

## Detection
`GET /v1/admin/social/status` (key set, flag, today's units); Sentry `SOCIAL_QUOTA_70`;
`SOCIAL_PLATFORM_UNAVAILABLE` (`HTTP_403`, `NETWORK`) in the job logs.

## Containment
`social_youtube_enabled` off: channel adds and reads refused (`FLAG_OFF`); posts fall
back to the seller's confirmation (no CPM without an API, V6 invariant 2). A leaked key:
rotate it in Google Cloud and the secret group (`CREDENTIAL_LEAK.md`).

## Recovery
Quota resets at midnight Pacific time at Google; our counters reset at Dhaka midnight,
so a few readings may wait one more run.

## Verification
Admin status shows the key, the flag and units used below 70 % of each share.
