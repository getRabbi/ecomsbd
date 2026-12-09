# Runbook: TikTok adapter (`app/social/connected.py`, V6 WP-H1.2)

Login Kit + Display API (`user.info.basic`, `video.list`) through the creator's OAuth
connection; access tokens last a day and are refreshed by `social_token_refresh`;
`video/query` reads up to 20 ids a call. Tokens encrypted per row, deleted with the
workspace.

**Status:** BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED (`verified_views: false` until then).

## Detection
`social_token_refresh` `failed`/`expired` counts; `HIRE_SOCIAL_EXPIRED` notices.

## Containment
`social_tiktok_enabled` off. Posts fall back to the seller's confirmation.

## Recovery
The creator reconnects; after approval set `TIKTOK_CLIENT_KEY/SECRET`, the manifest and
the flag.

## Verification
A test creator connects, `video.list` returns their videos, a reading is stored at L2.
