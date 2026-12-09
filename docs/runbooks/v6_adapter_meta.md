# Runbook: Facebook Page and Instagram adapters (`app/social/connected.py`, V6 WP-H1.2)

Graph API through the creator's own OAuth connection (Page token; Instagram professional
account linked to the Page). Insights need `pages_read_engagement`, `read_insights`,
`instagram_business_manage_insights`. Tokens are encrypted per row
(`SOCIAL_TOKEN_ENC_KEY`), never leave the API and are deleted with the workspace
(§2.10.11). An adapter-level token bucket with backoff on 4xx/429, no retry storms.

**Status:** BLOCKED: META_APP_REVIEW_REQUIRED. The manifests declare
`verified_views: false` until the review passes (no CPM on Facebook or Instagram).

## Detection
`last_error` on `social_connections`; `HIRE_SOCIAL_EXPIRED` notices; Meta app dashboard.

## Containment
`social_meta_enabled` off. A token problem affects one creator: they reconnect.

## Recovery
After App Review: set the app id/secret, flip the manifests' `verified_views` (ADR 0010,
a code change) and the flag, in that order.

## Verification
A test creator connects a Page, a post of theirs is read at L2.
