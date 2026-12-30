# Runbook: `portfolio_sync` (V6 WP-H1.3)

Nightly at 01:30 BDT (`cron(hour=19, minute=30)` UTC, timeout 20 min). For every proven
channel, oldest reading first (at most 1,000 a run): channel counts, the 30 newest items
and their stats, upserted into `portfolio_items` (a video's day-7 views kept for the view
model). A TikTok account is read the same night, but only its profile and the videos the creator chose:
no other video is stored (`v6_adapter_tiktok.md`).
Three YouTube units a channel from the `portfolio` share (2,000 a day). The run
stops 500 units short of the share (`PORTFOLIO_RESERVE_UNITS`, `stopped: QUOTA_RESERVE`)
so creators adding or proving a channel during the day still have units: 500 channels a
night; with more channels each one is refreshed every few nights (projection:
`python -m app.capacity.hires --channels N`). The next night carries on with the oldest.

## `social_sync`, hourly (minute 13)
The same reading for connected accounts whose numbers are older than 55 minutes: the profile and
its counts, and the 12 newest posts. The public page is rebuilt only when something it shows
changed. TikTok: only the profile (`tiktok_track` and the night read its videos). YouTube: at most
20 channels an hour, oldest first ((2,000 - 500) / 24 hours / 3 units), so with more than 20
channels each is read less often than hourly. When YouTube's units are used up, the other platforms
go on. An account whose login ended waits for the creator.

## Detection
Worker log `portfolio sync` and `social sync` (`channels`, `items`, `failed`, `stopped`: `QUOTA_RESERVE`,
`QUOTA` or `BUDGET`). The 70 % quota alert (`SOCIAL_QUOTA_70`, ERROR in Sentry).

## Containment
`social_youtube_enabled` off stops YouTube reads (portfolio and snapshots). Lower
`YOUTUBE_DAILY_UNIT_BUDGET` to leave more of Google's 10,000 for other projects.

## Flag
`social_youtube_enabled` (and the Meta/TikTok flags for their platforms). Live YouTube
needs `YOUTUBE_API_KEY` (BLOCKED: YOUTUBE_API_KEY_REQUIRED until the operator sets it).

## Recovery
Nothing to repair: missed channels are first in line the next night.

## Verification
`SELECT max(now() - stats_read_at) FROM social_channels WHERE status = 'VERIFIED'` below
the projection's "every N nights".
