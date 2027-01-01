# Runbook: TikTok (`app/social/tiktok.py`, `app/social/connected.py`)

Login Kit + Display API v2 with the creator's own OAuth connection. Four permissions:
`user.info.basic`, `user.info.profile`, `user.info.stats`, `video.list`. A creator may leave
some out on TikTok's page: the rest works and the screen says what is missing. We only read.

**Status (2026-12-30):** TikTok approved the production app: Live in the portal since 2026-12-30
02:24 (portal time) with the four permissions. The API and the worker run with
`TIKTOK_MODE=production` since 06:14 UTC that day. `social_tiktok_enabled` is on for everyone
since 09:07 UTC: the owner chose that over the slower steps under "After TikTok approves the app".
`verified_views` and `shop_sees_numbers` stay `false`.

First real sign-in through the production app: 2026-12-30 06:45 UTC, one normal creator workspace.
Seen working there: saying no on TikTok's page, leaving a permission out and adding it later,
the profile and its counts, choosing videos, adding one by link, refusing somebody else's video,
refresh by hand, disconnect (TikTok asked for all four permissions again afterwards) and reconnect.
TikTok gave access tokens of two hours, so the hourly refresh renews each of them every time.

## The two apps

| | Sandbox | Production |
|---|---|---|
| Keys | `TIKTOK_SANDBOX_CLIENT_KEY`, `TIKTOK_SANDBOX_CLIENT_SECRET` | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` |
| Who gets it | Workspaces marked as test (`tenants.is_test`), in either mode | Everybody else, only with `TIKTOK_MODE=production` |
| Level of its numbers | `T2`: shown to its owner and to a test shop, never published, never paid on | `L2` |

A normal workspace can never reach the Sandbox, and a test workspace never the production app,
also when a pair of keys is missing: TikTok is then closed for it.
The keys go into the Northflank secret group of the API **and** the worker, with
`SOCIAL_TOKEN_ENC_KEY` (32+ random characters). Never into the web app, the repo or a chat.
Changing `SOCIAL_TOKEN_ENC_KEY` later makes every stored connection unreadable
(`TOKEN_UNREADABLE`). Put the old key back and nothing is lost; without it the creators must
connect again.

Redirect address in both apps, exactly: `https://api.ecomsbd.com/v1/social/oauth/tiktok/callback`.

## Turning the Sandbox on for one test creator

1. Put the three settings above in place; leave `TIKTOK_MODE` at `sandbox`. Restart.
2. Admin panel: mark the creator's workspace (and the test shop's) as test.
3. Admin panel, Flags, choose that shop, `social_tiktok_enabled` on **for this shop only**.
4. The TikTok account must be a target user of the Sandbox in TikTok's developer portal.

## How a connection works

* Start: `state` is random, works once, ten minutes, and carries the user and workspace.
* TikTok sends the browser to our callback. The code is stored encrypted for five minutes
  behind a one-time ticket, and only the signed-in user who started can finish with it.
* A TikTok account serves one workspace (`SOCIAL_CHANNEL_CLAIMED` otherwise).
* Access tokens are short-lived (their life is read from TikTok's `expires_in`) and refresh
  tokens rotate at each use: every refresh
  is locked per connection and committed at once. Only TikTok's own `invalid_grant` (or the
  end of the refresh window) marks a connection `EXPIRED`; an outage never does, however long.
* The hourly refresh serves only workspaces whose flag is on and whose app is the one the
  connection was made through. The others keep their tokens and are renewed when they are back.
* Disconnect: revoke at TikTok, then delete the connection, the channel, its videos and
  their readings. If TikTok does not answer, our copy is deleted all the same. A hire keeps
  the readings its money was worked out from.

## Numbers (`tiktok_track`, every 5 minutes)

Only chosen videos and handed-in posts are read, 20 to a call, one run per account at a time.

| Age of the video | Read about every | Setting |
|---|---|---|
| First 24 hours | 10 minutes | `TIKTOK_TRACK_FIRST_DAY_MINUTES` (5-60) |
| Day 2 to 7 | 45 minutes | `TIKTOK_TRACK_FIRST_WEEK_MINUTES` |
| Later, until day 30 or the end of the paid job | 4 hours | `TIKTOK_TRACK_LATER_MINUTES`, `TIKTOK_TRACK_DAYS` |
| After that | once a night (`portfolio_sync`) | |

These readings (`video_readings`) are for the screens. Settlement and recheck read on their
own schedule (`metric_snapshots`) and are not changed by the tracker. A failed reading
never replaces a good one; a number TikTok leaves out stays empty and is shown as "—".
A 429 stops the run; a video that fails is tried later and later.

## Money

`HireMoney.held_for` stops a hire before settlement and recheck: `SANDBOX` for a post read
through the Sandbox, `TIKTOK_APP_APPROVAL_REQUIRED` for a price per TikTok view while
`verified_views` is `false`. Nothing is paid by itself, and nobody is left guessing: the
hire's timeline says `MONEY_HELD` once per step (settle, recheck), both sides get a notice, and
staff get an alert (not for `SANDBOX`). Support opens a dispute on the hire and decides the
amount; a Sandbox hire can only be refunded.

Do not turn `verified_views` on with the app approval alone. TikTok's Developer Terms ask for
written consent for commercial use of its data: get TikTok's written answer on (a) showing a
creator's numbers to the shop that hired them and (b) paying by views, first.

## What a shop sees

`shop_sees_numbers: false` in `manifests/tiktok.yaml`: a shop gets the link of the post, whether
it is still up, and its own clicks and orders. TikTok's views, likes, comments, shares, title and
picture are kept from it on the hire page, in the readings, in campaign results, on result cards
and in view forecasts, in the Sandbox too. Its views are also no filter, order, comparison or
"Verified views" badge in the shop's creator search. The creator sees all of it. What the creator
publishes on their own profile (follower count, the chosen videos' views, typical views and
engagement) is public, as the privacy policy says. Change it only with
TikTok's written yes to (a), in a reviewed pull request, together with the privacy policy.

## After TikTok approves the app

Nothing here happens by itself, and each step has its own yes from the owner.

1. **Evidence.** The portal shows the app as Live with the four permissions. Keep a screenshot
   and the date. TikTok's answers on (a) and (b) are filed; without them both stay off.
2. **Pages.** The TikTok parts of the privacy policy, terms and deletion page are approved and live.
3. **Ready.** API and worker healthy on the same build, `social token refresh` and `tiktok_track`
   without errors for 24 hours in the Sandbox. `social_tiktok_enabled` has no row for everyone.
4. **Switch the app.** `TIKTOK_MODE=production` in the secret group, restart API, then worker.
   Nobody new gets in yet: the flag is still off for every normal workspace.
5. **One creator** who agreed: the flag on for that workspace. Connect, choose a video, compare
   the numbers with the TikTok app, disconnect, connect again. Watch 24 hours.
6. **Five to ten creators**, three days. Go on only with no `EXPIRED` that the creator did not
   cause, no `RATE_LIMITED` stop, and no number shown to a shop.
7. **Everyone**: the flag on without a workspace. The public site still promises no TikTok views
   (`views_tiktok` stays `COMING_SOON` while `verified_views` is `false`).

Going back, fastest first: the flag off (connections and numbers stay), then
`TIKTOK_MODE=sandbox` and a restart. Production connections are then left alone, not ended.

## Detection
Worker log `tiktok_track` (`calls`, `read`, `failed`, `busy`, `stopped`) and
`social token refresh`; `HIRE_SOCIAL_EXPIRED` notices. On screen: "numbers are old", "no
longer returned", "not connected".

## Containment
`social_tiktok_enabled` off, for one shop or for everyone: no new connections and no reads.
Numbers already read stay visible; posts fall back to the seller's confirmation.

## Recovery
The creator connects again in `/studio/channels`. Never copy a token by hand.

## Verification
The test creator connects, sees their profile and videos, adds one to the portfolio, and
"Last read" moves. The numbers equal those in the TikTok app at the same moment.
