# Runbook: `social_token_refresh` (V6 WP-H1.2)

Hourly (minute 41, timeout 5 min). Refreshes TikTok tokens that expire within two hours;
marks connections TikTok refused (`invalid_grant`) or whose refresh window ended `EXPIRED`
and tells the creator (`HIRE_SOCIAL_EXPIRED`). An outage or a 429 is tried again next hour.
Each connection is locked and committed alone: TikTok ends the old refresh token at once. Meta Page tokens do not expire this way.
Skipped while `SOCIAL_TOKEN_ENC_KEY` is unset.

## Detection
Worker log `social token refresh` (`refreshed`, `expired`, `failed`, `retry`). Many `failed` at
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
No LIVE connection with `expires_at < now()`.
