# V6 kill switches (Creator Hire, WP-H6.5)

Every V6 feature ships behind a flag that **defaults off** (V5 §1.2). Flags are
`feature_flags` rows, read per request and per job run (no deploy); the operator flips
them (`MARKET_KILL_SWITCHES.md` has the SQL). V6 also needs the V5 marketplace flags for
the workspace (`market_enabled`).

**What no flag stops, on purpose:** the timers and money of work already under way
(`hires_sla`, `hires_settle`, `metrics_snapshot`, `metrics_integrity`). A funded hire is
settled, refunded or disputed by its own rules whatever the flags say: turning features
off never strands money or a creator's pay.

## Flags

| Flag | Scope | Off means | Turn off when |
|---|---|---|---|
| `hire_enabled` | per workspace | The workspace's paid-work pages and routes answer `HIRE_DISABLED` 403; the public channel profile hides at once; no new campaigns, bids, offers or hires | One shop or creator misbehaves; a privacy problem on profiles |
| `hire_campaigns_enabled` | global | No new campaigns, bids or invites; Opportunities and the digest stop; campaigns under way keep their hires | Spam briefs, moderation backlog |
| `hire_direct_enabled` | global | No direct offers (rate-card or custom); hires from campaigns go on | Direct-offer abuse |
| `hire_swarm_enabled` | global | No new swarm campaigns or joins; funded slots go on, unfilled ones are refunded at intake end | Swarm money trouble |
| `hire_cpm_enabled` | global | No new CPM / FLAT+CPM terms; running ones settle on their readings | Doubt about readings or the quota |
| `hire_direct_unprotected_enabled` | global | DIRECT-Unprotected offers refused; ESCROW only (needs the partner) | Non-payment complaints between parties |
| `social_youtube_enabled` | global | No YouTube channel adds or reads; posts fall back to seller confirmation (no CPM) | Quota exhausted daily, key leaked, API outage |
| `social_meta_enabled` | global | No Facebook/Instagram connections or reads | Meta app problem, token leak |
| `social_tiktok_enabled` | global or per workspace | No TikTok connections, reads or token renewals; connections and numbers already read stay | Same for TikTok |
| `overlay_studio_enabled` | global | Overlay kits refused; files already downloaded are the creator's | A wrong QR or code on kits |
| `creator_explore_enabled` | global | Explore, shortlists, compare, Spotlight and leaderboards answer 403 | Profile scraping, a privacy leak in cards |
| `hire_ai_helpers_enabled` | global | AI brief, pitch, script and review notes refused (no model call) | LLM spend, a bad suggestion |

V5 flags that also act on V6: `market_reviews_enabled` (writing hire reviews),
`market_digest_enabled` (the 10:10 hire digest), `market_escrow_enabled` (funding,
releases and refunds through the rail), `market_disputes_enabled` (V5 disputes only;
hire disputes follow the hire's rules).

## Settings that act as switches (Northflank env, needs a restart)

| Setting | Effect |
|---|---|
| `YOUTUBE_API_KEY` unset | YouTube adapter unavailable (`YOUTUBE_API_KEY_REQUIRED`); posts need the seller's confirmation |
| `YOUTUBE_DAILY_UNIT_BUDGET` | Units a Dhaka day for all V6 YouTube calls (default 5,000; the snapshot share 3,000, portfolio 2,000) |
| `SOCIAL_TOKEN_ENC_KEY` unset | No OAuth connection can be made; `social_token_refresh` skips |
| `META_APP_ID/SECRET` (Facebook), `INSTAGRAM_APP_ID/SECRET`, `TIKTOK_CLIENT_KEY/SECRET` unset | Those platforms answer their `*_REQUIRED` code |
| `YOUTUBE_OAUTH_CLIENT_ID/SECRET` unset | No signing in with Google; a channel is proven with a code instead |
| `TIKTOK_MODE` | `sandbox` (default): test workspaces only, through the Sandbox app. `production`: everyone else too (`v6_adapter_tiktok.md`) |
| Pricing Book (`/v1/admin/pricing`; no longer a setting) | Fees of new hires only (each hire freezes its own) |
| `HIRE_DIRECT_MAX_PAISA` | The most an unprotected hire may be (default ৳10,000) |
| `HIRE_CPM_HOLDBACK_BPS`, `HIRE_RECHECK_DAYS`, `HIRE_RECHECK_DROP_BPS`, `HIRE_KILL_FEE_BPS` | Terms of new hires; running ones keep theirs |
| `MARKET_AI_DAILY_GLOBAL_CAP=0` | No marketplace or hire LLM call for anyone today |

## Order of switching off in an incident

1. The narrowest: one workspace's `hire_enabled`, or one platform flag.
2. `creator_explore_enabled` and `hire_enabled` for everyone if anything public or a
   profile leaks (the public channel profile hides at once).
3. `hire_campaigns_enabled` / `hire_direct_enabled` to stop new work.
4. Never delete rows or edit amounts: corrections are hire disputes (support).

## Verification after a switch
The feature's route answers 403 `HIRE_DISABLED` (or `FLAG_OFF` 503 for a platform) from
a test account; `campaign_digest` logs `skipped`.
