# ADR 0010 — SocialPlatform port and manifests

Status: Accepted · 2026-12-07 · V6 WP-H0.1

## Context

V6 reads channel and content statistics from YouTube, Facebook Pages, Instagram and TikTok.
The platforms differ in what they can prove (public counts vs. owner-only insights), in what
they need (an API key, an OAuth connection, an approved app) and in their quotas. Only
YouTube is usable on day one; Meta and TikTok need app reviews that the operator has not
completed. The V4 rule "an unverified provider capability is unsupported" applies.

## Decision

1. **One port**, `social.SocialPlatform` (V6 §6.2): `resolve(url)`, `read_stats(refs)` (batched),
   `channel_profile(conn, channel_id)`, `recent_items(conn, channel_id, limit)`. Adapters:
   `youtube_public`, `meta_page`, `instagram`, `tiktok`, plus an in-memory fake per platform
   for tests and local runs.
2. **A YAML manifest per platform** (`social/manifests/<code>.yaml`) declares what the adapter
   can do: `verified_views`, `needs_connection`, `account_types`, `batch_size`, `quota_cost`,
   `audience_breakdown`, `embed`, `rate_limit`. Code reads capabilities only from the manifest;
   a capability a manifest does not declare is unsupported. CPM is offered only where the
   manifest says `verified_views: true` and the creator's connection (if one is needed) is live.
3. **Ownership is proven, never assumed**: OAuth for connected platforms; for YouTube public, a
   one-time code the creator puts in the channel description or a video description, checked
   through the API. A deliverable link must resolve to a proven channel.
4. **Settlement never calls a platform.** Adapters write append-only snapshots through the
   `metrics_snapshot` job inside quota buckets (YouTube ≤ 3,000 units/day for snapshots, alert at
   70 %); `settle()` reads those rows only.
5. **Tokens** are encrypted with `SOCIAL_TOKEN_ENC_KEY`, never logged and never returned by the
   API; deleting a creator revokes and deletes them.
6. Live use of an adapter waits for its approval: Meta and TikTok ship as fakes with recorded
   fixtures and `BLOCKED: META_APP_REVIEW_REQUIRED` / `BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED`;
   YouTube waits for `YOUTUBE_API_KEY` (`BLOCKED: YOUTUBE_API_KEY_REQUIRED` until the operator
   adds it). Each adapter has its own flag (`social_youtube_enabled`, `social_meta_enabled`,
   `social_tiktok_enabled`), default off.

## Consequences

- Turning on a platform after its review is a manifest + flag change, not a money change.
- Tests never touch the network: adapters are exercised with recorded fixtures and fakes.
- Quota exhaustion degrades to "reading delayed", never to an estimated amount.
