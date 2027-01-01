# Test marketplace and fixes: build ledger

Base: main `0d19688` · **One branch (`market/test-run`), one draft PR, one merge, in Part D**

**Done and released on 2026-12-25 (PR #210, main `4102746`, `a81001`); the test accounts were made on production on 2026-12-27.**

## Now

| Part | What | State |
| --- | --- | --- |
| A | Fixes from the 20-account run (A1-A10) | done |
| B | One video per listing | done; the bucket has its CORS rule (below) |
| C | Preview of a test shop's deal and order page | done |
| D | Full suites, release, test accounts, report | done |

## Process

- One commit per part. Targeted tests per part, the full suites once, in Part D.
- Old phone apps stay installed: API fields are only added.
- Public repo: no secrets, emails or passwords here.
- Asked in chat first: the bucket's CORS rule, the production migration, the merge, the seed run.

## Decisions

- **T-D1 Masking on read as well as on write (A1).** `masked_note` is used in both places, so rows from before this release need no data migration.
- **T-D2 Which briefs wait (A2).** A brief that pays anything besides commission is refused at publish while the shop cannot hire; commission-only briefs go out. This is the rule the web notice already used. Swarms keep their own wallet check. Briefs that are open stay open. The refused brief stays one draft, and the screen opens it.
- **T-D3 The inbox line (A3)** is worded from the message body, which every API version sends. The phone's inbox list shows only the deal title, so it needed no change.
- **T-D4 `deal_full` (A4)** is one count per list, not one per invite.
- **T-D5 Categories (A7).** A shop's old free-text category stays selectable until the shop picks one; a saved name is matched to its category.
- **T-D6 Singular forms (A8)** are written in the text itself: `{n|click|clicks}`, on web and phone.
- **T-D7 Who holds the money (A9).** Also reworded: "ecomsbd pays this out to you" on the creator's home. The line for unprotected hires ("this money is not with ecomsbd") was already right and stays.
- **T-D8 Hires (A10).** The feature list now follows the rule of the hire routes: the global row or the workspace row. `/me` has `hires_open`: true when hires are open here or the workspace already has one. Reading the list then works, also after the switch is turned off; making a new hire does not.

- **T-D9 Where the video goes.** The browser PUTs to `market-uploads/…` with a link that signs type and size (15 minutes). Confirming reads the MP4 index with ranged reads, then copies the file to `market/…`, only while its ETag is still the one that was checked: the upload link stays valid for a while, and what is shown must be what was checked. Replaced and removed files are deleted after the change is committed; unconfirmed uploads go in a nightly job after 24 hours.
- **T-D10 What is refused:** anything but an MP4 with H.264 pictures, fragmented files (their index does not hold the real length), over 30 MB, over 60 seconds, a listing without a photo. The web form checks the same before the upload starts. At most 20 upload links an hour per shop.
- **T-D11 Lists carry `video_seconds` only,** the play mark needs no link; one deal carries `video_url`.
- **T-D12 Like the photos:** staff see the video in the review queue; ending a listing or deleting an account keeps the files the way photos are kept.
- **T-D13 Phone:** plays the video on the deal page (`video_player`), and hands out the files in the share panel. Its feed cards show no photos, so there is no play mark there.

- **T-D14 The preview (C).** `<expires>.<HMAC>` over the slug, with the link key, for one hour. `/go/{code}` adds it when the deal belongs to a test shop, and the shop's own deal page has one for "Open it as a buyer". The public deal read shows the hidden deal only with a valid token for that slug, never from a cache, and says `test_shop`. The market pages already send `noindex`.
- **T-D15 The landing order needs no token.** It has always taken orders for a live deal of a test shop; only the page in front of it was closed. Nothing was changed there.
- **T-D16 Test shops in shared numbers.** Now left out as well: the trend average, the click and take averages per category, the hold estimator, price benchmarks, accepted-bid odds, click and order rates across the network, promotion results. A test shop's own numbers still count for itself.
- **T-D17 Test shops and real people.** Two gaps closed before the test accounts are made: a new deal of a test shop is announced to test creators only, and a real shop is never recommended a test creator (recommended, lookalike, paid-job matches, the weekly spotlight).
- **T-D18 A deal that is not live** says "This deal is not available now".

- **T-D19 The seed script** (`backend/tools/seed_test_market.py`) ran against a local stack of this branch: 10 shops, 10 creators, 20 live listings; a second run added nothing; `check` agrees, and the public lists stay empty. Two changes: it also takes the staff sign-in (`ADMIN_ACCESS_JWT`) where a token alone is refused, and it prints no e-mail address.

## Bucket CORS rule (set on 2026-12-25; there was none before)

`PUT` from `https://app.ecomsbd.com`, allowed header `content-type`, max age 3600. Reading needs no rule: photos and videos are shown with plain `img` and `video` elements.

## Release order

`a81001` by hand first (it only adds columns, so today's API keeps working), then the web, then the merge, which deploys API + worker. The public site is built from the web app and needs its own deploy (the deal and order pages changed).

## Open

- A video upload on production has not been tried yet. It worked in a real browser on a local stack with the same bucket rule.
- **The creators' deal feed and test deals.** A page of the feed is cut to 20 entries first, and test shops' deals are taken out for a real creator after that (`_page_view` in `api/v1/discovery.py`). Nothing leaks, but a page can come out short or empty while real deals wait on the next one. Leave them out when the candidates are picked. Found by reading the code, not reproduced.
- The phone app's part reaches people with the next Android build.
- Photos and videos stay in storage after a listing ends or an account is deleted, as photos always did.

## Log

- 2026-12-27, the test accounts (UTC). `seed` 06:39 to 07:06, then `check`: 10 shops and 10 creators approved, 20 live listings; every shop has one application waiting, every creator one deal and one invite. No call of the run was refused. Seen on production afterwards: every new workspace carries the test mark, no notice went to a workspace that is not a test one, the public deal and creator lists show none of them, a test deal and a test creator's page answer 404, no error in the logs of API and worker. The worker logged `DISCOVERY_EMBED_DEGRADED` 12 times: without embeddings a new listing takes the vector of its category, as designed.
- 2026-12-25, release (UTC). Backup, `a81001`, web, public site, merge 20:14, API + worker 20:17. The live check passed 40 of 40, before and after the watch. The first 10-minute watch was cut short when the computer went to sleep; a full one on 2026-12-26 passed 76 of 76. Hire switches were read before the release and not changed.
- Part D, full run in CI (SQLite and PostgreSQL, web, Flutter): one finding, twice: the new nightly job `market_video_cleanup` had no runbook and was missing from the capacity bench. Both added.
- Part D, browser walk on a local stack: the seller adds a video with only the CORS rule below in place, a file that is no video is refused; `/go` opens a test shop's order page, the order becomes a draft; without a token the page says the deal is not available (EN, BN); video plays on the order, deal and studio pages; nothing overflows at 390 px. The two filters above the notices now share the width on a phone.
- Part C: targeted backend tests pass (test shops, discovery, prices, promotions, statement counts); web tests, types and lint clean.
- Part B: targeted backend, web and Flutter tests pass, and the header check reads a real MP4 file. Migration `a81001` (`video_key`, `video_seconds` on the listing and its public projection).
- Part A: targeted backend, web and Flutter tests pass; web types and lint clean, `flutter analyze` clean.
