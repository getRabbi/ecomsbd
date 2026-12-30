# TikTok app review: demo video and checklist

For the owner. Nothing here is submitted by itself. The app stays a draft until the owner
presses Submit in TikTok's developer portal.

**State on 2026-12-30:** submitted by the owner and approved by TikTok. The production app is Live
with the four permissions. What follows is kept as the record of the submission; the rollout is
in `docs/runbooks/v6_adapter_tiktok.md`.

**State on 2026-12-29:** the code is ready in a pull request, checked against a local
stand-in for TikTok. No real TikTok account has been connected yet. The video below can be
recorded only after the "Before recording" list is done. The keys are in Northflank (API and
worker) since 2026-12-29; both read them at their next start.

## What each permission does in the video

| Permission | Where the reviewer sees it |
|---|---|
| `user.info.basic` | Name and picture of the connected account (step 6) |
| `user.info.profile` | @username, bio, verified badge, "Open TikTok profile" (step 6) |
| `user.info.stats` | Followers, Following, Total likes, Videos (step 7) |
| `video.list` | "Choose videos", the portfolio, "Numbers" (steps 8 to 11) |

## Before recording

- [ ] The pull request is merged and deployed (owner's decision; release freeze first).
- [ ] Both legal links are visible on https://ecomsbd.com without a menu. Their TikTok parts
      are a separate pull request that waits for the owner's and a lawyer's approval. The video
      does not claim them; submit the app only when they are live.
- [x] In Northflank, API **and** worker: `TIKTOK_SANDBOX_CLIENT_KEY`,
      `TIKTOK_SANDBOX_CLIENT_SECRET`, `SOCIAL_TOKEN_ENC_KEY`; `TIKTOK_MODE=sandbox`.
- [ ] Both restarted (the deployment does it).
- [ ] The Sandbox in TikTok's portal has the same redirect address as
      `docs/runbooks/v6_adapter_tiktok.md`, the four permissions, and the test account as a
      target user.
- [ ] One creator workspace marked as test, `social_tiktok_enabled` on for that shop only.
- [ ] The test TikTok account has at least 3 public videos, and nothing private on screen.
- [ ] A clean browser window: English, 1280 x 720 or larger, no bookmarks bar, no other tabs,
      no notifications. Signed out of TikTok, so that the sign-in page shows.

## Recording rules

* 2 to 3 minutes, MP4 or MOV, 50 MB at most (TikTok takes up to 5 files).
* The address bar stays visible: `ecomsbd.com`, `app.ecomsbd.com`, then `tiktok.com`.
* One take from step 4 to step 7, so that the permission page and the way back are seen.
* Pause the recording while a password or a code is typed. Never show the developer portal,
  Northflank, keys, or a customer's data.
* Show only what really happens. If something fails, fix it and record again.

## Script

| # | Time | On screen | Caption |
|---|---|---|---|
| 1 | 0:00 | https://ecomsbd.com, slowly down to the footer | ecomsbd is a workspace for online sellers and creators in Bangladesh. |
| 2 | 0:10 | The Terms and Privacy Policy links in the footer; open the Privacy Policy; back | The Terms and the Privacy Policy are linked on the website. |
| 3 | 0:20 | https://app.ecomsbd.com, signed in as the creator; Profile, Channels | A creator signs in and opens Profile, then Channels. |
| 4 | 0:32 | The TikTok card before connecting | Before connecting, the creator reads what each permission is for. We only read. |
| 5 | 0:45 | Connect TikTok; TikTok's own page with the permissions; Continue | The creator signs in on TikTok and allows the permissions there. |
| 6 | 1:05 | Back on Channels: picture, name, @username, bio, Open TikTok profile | user.info.basic and user.info.profile show which account is connected. |
| 7 | 1:17 | Followers, Following, Total likes, Videos; "Last read" | user.info.stats shows the account's own counts and when they were read. |
| 8 | 1:27 | Choose videos; scroll; Show more | video.list lists the creator's own public videos. Nothing is saved yet. |
| 9 | 1:40 | Tick two videos; Add 2 to portfolio | Only the videos the creator ticks are added to the portfolio. |
| 10 | 1:50 | Portfolio: Feature one, Hide one, Remove one | The creator can feature, hide or remove a video at any time. |
| 11 | 2:02 | Numbers: views, likes, comments, shares, the time; Open on TikTok | Views, likes, comments and shares come from TikTok, with the time of the last reading. |
| 12 | 2:17 | Disconnect; the question; Yes, disconnect; the card is empty again | Disconnect ends our access at TikTok and deletes the account's data from ecomsbd. |

The captions with times are in `tiktok_demo_captions.srt`. Move the times to fit the take.

## Text for the review form

**What the app does.** ecomsbd is a web workspace for online sellers and content creators in
Bangladesh. A creator connects their own TikTok account to show their profile and chosen
public videos in their ecomsbd portfolio, and to follow those videos' numbers.

**user.info.basic**: to show the creator which TikTok account is connected.
**user.info.profile**: to show the username, bio, verified badge and profile link in the studio.
**user.info.stats**: to show the creator's follower, following, like and video counts.
**video.list**: to let the creator choose from their own public videos and see the views,
likes, comments and shares of the chosen ones.

Say openly that a creator can hand in the link of a post for a paid job, and that the shop gets
the link but none of TikTok's numbers: see the next section.

## Open question for TikTok, before going live

TikTok's Developer Terms do not allow commercial use of its data without written consent, and
TikTok points campaign measurement to TikTok for Business. We found no page that clearly
allows showing a creator's numbers to the shop that hired them, or paying by views. So:

1. Ask TikTok's developer support in writing about both uses, and keep the answer.
2. Until there is a written yes, payment by TikTok views stays off (`verified_views: false`)
   and shops do not see TikTok's numbers (`shop_sees_numbers: false`).
3. A yes to one is not a yes to the other. Each is switched on by its own pull request.
4. The alternative for campaign numbers is TikTok for Business (TikTok One / Marketing API),
   which is a separate application.

## After the video

- [ ] Watch it once: no password, key, e-mail address or customer data.
- [ ] Upload it in the portal, read the form again, and submit only when all the above is done.
