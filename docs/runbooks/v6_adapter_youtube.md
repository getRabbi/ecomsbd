# Runbook: YouTube adapter (`app/social/youtube.py`, V6 WP-H1.1)

Public Data API v3 with the server key `YOUTUBE_API_KEY`: `videos.list`, `channels.list`,
`playlistItems.list` (1 unit each, 50 ids a call). Budget (spec §1.4):
`YOUTUBE_DAILY_UNIT_BUDGET` (default 5,000 of Google's 10,000) split `snapshots` 3,000 /
`portfolio` 2,000, counted in Redis per Dhaka day; one ERROR alert a day per share at 70 %.
A unit is taken before each call; an empty share raises `SOCIAL_QUOTA_EXHAUSTED` and the
reading waits. Redis down → no unmetered calls (`QUOTA_COUNTER_DOWN`).

The newest videos come from the uploads playlist that `channels.list` names
(`contentDetails.relatedPlaylists.uploads`). YouTube answers 404 `playlistNotFound` for that
playlist while a channel has no public video, so it is not asked for when `videoCount` is 0. When
only the videos cannot be read, the channel's own numbers are stored and the error is still raised.

**Whose channel it is.** Two ways to prove it, both level L1:

* *Signing in with Google* (`YOUTUBE_OAUTH_CLIENT_ID`, `YOUTUBE_OAUTH_CLIENT_SECRET`, both or
  neither): one permission, `youtube.readonly`, used for one call (`channels.list?mine=true`) and
  handed back at once. No token is stored; the numbers come from the public API.
* *A code* in the channel's or a video's description, where there is no Google client.

**Set up in Google Cloud** (the project of the API key): an OAuth client of type "Web application"
with the redirect `<API>/v1/social/oauth/google/callback`; on the consent screen the home page,
privacy policy and terms of `ecomsbd.com` and the scope `youtube.readonly`; then publish it. Until
Google has verified the app, people see a warning page first and at most 100 of them can connect.

**Status (2027-01-02):** the API key and the OAuth client are set. `social_youtube_enabled` is on
for the test creator only; the app is not verified by Google.

## Detection
`GET /v1/admin/social/status` (key set, flag, today's units); Sentry `SOCIAL_QUOTA_70`;
`SOCIAL_PLATFORM_UNAVAILABLE` (`HTTP_403`, `NETWORK`) in the job logs; `youtube: call refused`
with the call, the status and Google's own `reason`.

## Containment
`social_youtube_enabled` off: channel adds and reads refused (`FLAG_OFF`); posts fall
back to the seller's confirmation (no CPM without an API, V6 invariant 2). A leaked key:
rotate it in Google Cloud and the secret group (`CREDENTIAL_LEAK.md`).

## Recovery
Quota resets at midnight Pacific time at Google; our counters reset at Dhaka midnight,
so a few readings may wait one more run.

## Verification
Admin status shows the key, the flag and units used below 70 % of each share.
