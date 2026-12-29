# Runbook: `social_token_refresh` (V6 WP-H1.2)

Hourly (minute 41, timeout 5 min). Refreshes TikTok tokens that expire within two hours;
marks connections TikTok refused (`invalid_grant`) or whose refresh window ended `EXPIRED`
and tells the creator (`HIRE_SOCIAL_EXPIRED`). An outage, a 429 or a mistake in our own keys is
tried again every hour, for as long as the refresh token lives; the healthy ones go first.
A workspace whose flag is off, or that belongs to the other TikTok app, is left alone (`skipped`).
Each connection is locked and committed alone: TikTok ends the old refresh token at once. Meta Page tokens do not expire this way.
Skipped while `SOCIAL_TOKEN_ENC_KEY` is unset.

## Detection
Worker log `social token refresh` (`refreshed`, `expired`, `failed`, `retry`, `skipped`). Many `retry` at
once: the platform or our app credentials (see `v6_adapter_tiktok.md`).

## Containment
`social_tiktok_enabled` / `social_meta_enabled` off: no new connections and no reads;
expired connections stay expired until the creator connects again.

## Flag
`social_meta_enabled`, `social_tiktok_enabled`. Live use BLOCKED until the platforms
approve the app (META_APP_REVIEW_REQUIRED, TIKTOK_APP_APPROVAL_REQUIRED).

## Recovery
An expired connection cannot be refreshed by us: the creator reconnects from
`/studio/channels`. Never copy a token by hand; tokens are encrypted per row.

## Verification
No LIVE connection with `expires_at < now()` in a workspace TikTok is open for.
