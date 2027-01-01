# Runbook: Facebook Pages and Instagram (`app/social/oauth.py`, `app/social/connected.py`)

A creator connects by signing in at the platform. Two separate logins of one Meta app:

| | Facebook Page | Instagram |
|---|---|---|
| Login | Facebook Login (`www.facebook.com`) | Instagram Login (`www.instagram.com`), no Page needed |
| Keys | `META_APP_ID`, `META_APP_SECRET` | `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET` (their own pair) |
| Permissions | `pages_show_list`, `pages_read_engagement`, `read_insights` | `instagram_business_basic`, `instagram_business_manage_insights` |
| Account | every Page the person may see insights for | one professional account (Creator or Business) |
| Token | Page token from a long-lived login, no end date | 60 days, renewed ten days before its end (`social_token_refresh`) |
| Read from | `graph.facebook.com` | `graph.instagram.com` |

Graph API version: `GRAPH_VERSION` in `oauth.py`. Meta removes a version about two years after its
release; v21 ends on 2027-01-21. Check the changelog twice a year.

We only read. Tokens are encrypted per row (`SOCIAL_TOKEN_ENC_KEY`) and never leave the API.
`verified_views` stays `false` in both manifests: nothing is paid by these views, and the public
site promises no verified views there.

**Status (2026-12-30):** built and tested against recorded answers. `social_meta_enabled` is off.
Not yet seen with a real account: which insight names a Page's videos answer to, and whether
`/{page}/videos` may be listed (the reader falls back to `/{page}/video_reels`).

## Who can connect

Until Meta's App Review only people with a role on the app (admin, developer, tester) get through
the login. For everyone else: Business Verification, then App Review with Advanced Access for the
five permissions above.

## Set up in the Meta app dashboard

1. Facebook Login > Settings: valid redirect `<API>/v1/social/oauth/meta/callback`; deauthorize
   callback `<API>/v1/social/oauth/meta/deauthorize`; data deletion request URL
   `<API>/v1/social/oauth/meta/data-deletion`.
2. Instagram > API setup with Instagram login > Business login settings: redirect
   `<API>/v1/social/oauth/instagram/callback`; deauthorize `.../instagram/deauthorize`; data deletion
   `.../instagram/data-deletion`. The Instagram app id and secret are on the same page.
3. Put `INSTAGRAM_APP_ID` and `INSTAGRAM_APP_SECRET` in the API's secret group (both or neither),
   restart the API, then the worker.
4. `social_meta_enabled` on for one workspace whose owner has a role on the app; connect, compare
   the numbers with the platform's own app, disconnect. Then App Review; then everyone.

## When a person removes ecomsbd at Meta

Meta calls `deauthorize` or `data-deletion`, signed with the app's secret. The connection, the
channel, its posts and their readings are deleted at once; an audit row (`social_data_request`)
keeps a random code and the number of accounts, and `<API>/v1/social/oauth/deletion/<code>` answers
with it. What a paid job was settled on stays with the job.

## Detection
Worker log `social sync` (`channels`, `failed`, `stopped`), `social token refresh`; `last_error` on
`social_connections`; `HIRE_SOCIAL_EXPIRED` notices; the Meta app dashboard.

## Containment
`social_meta_enabled` off (for everyone or one workspace): no new logins and no reads; what was read
stays. A token problem affects one creator: they connect again.

## Verification
`GET /v1/social/accounts` of a test creator: the Page and the Instagram account `LIVE`, `read_at`
less than about an hour old.
