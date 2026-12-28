# ecomsbd: Marketplace redesign V2 (homes, creators, full profiles, Today cards)

Checked on main `4102746` (2026-12-26, after PR #210). Migration head: `a81001`.

The design is final and approved. It is in `docs/design/marketplace-v2/`: twelve pages that open in a browser and work when clicked, the same pages as pictures in `screens/`, and the sample photos in `img/`.

**Most of the engine already exists. Do not build it again.** Rate cards, rush prices, channel numbers with their source, portfolio videos, reviews, compare, similar creators, shortlists, price ranges, matching, availability and badges are all live in the backend. Shops hardly see them. This work puts them on the screen and adds four small things.

How to use it:
1. Unzip the pack in the repo root. It adds `docs/build/MARKETPLACE_V2_PROMPT.md` and `docs/design/marketplace-v2/`.
2. Paste **Prompt A** into Claude Code.
3. After every "Checkpoint saved", start a new session and paste **Prompt B**.

There is one branch and one merge, at the end.

---

## Part 1: What exists, what is missing

| Design element | Source today | To do |
| --- | --- | --- |
| Creator cards, match, "Sells fashion, like you" | `GET /discovery/seller/feed` (`api/v1/discovery_seller.py`, `discovery/seller_feed.py`): chips, reasons, saved, following | Add price, views, rating, delivered band, badges, availability and one review line to `_creator_views` |
| Format tiles, prices per format, sort | `RateCardPackage` in `market_public_creators.rate_card`, `GET /creators/explore` | Add the lowest price per format to the card |
| Compare | `GET /creators/compare` (up to 4) and the shell of a compare view on Explore | New look only |
| People also look at | `GET /creators/{handle}/similar` | New look only |
| Full creator profile | `GET /network/creators/{handle}`, `/reviews`, `channel_card()` | Rates and channels are hidden while hiring is off (see D3) |
| "A fair price" bar | `discovery/hire/prices.py`, `advice.py` (a cell answers from 30 data points) | One read for a shop; hidden without an answer |
| Reviews, bars, tags, replies | `reviews/summary.py` | New look only |
| Shop full profile | `GET /network/brands/{shop_id}`, `/reviews` | Deals need photo and pay; add the payment strip (D6) |
| "Creators brought you", best creator, team | `GET /market/seller/overview`, `/counts` | New look only |
| "Videos that sold" | `_post_sold()` in `seller_feed.py` | A small list across the network |
| Creator home money, share kit, level, brands | `StudioHomeBlocks.tsx`, `/market/earnings/summary`, `/market/trust` | New look only |
| "Shops looked at your profile" | `EXPLORE_PROFILE_VIEWED`, once a day per shop and creator | A read for the creator (D7) |
| **Today cards** | nothing | New: table, routes, viewer, composer |
| **5 matches a day** | the feed | New: a stable daily pick |
| **Budget finder** | rate cards | New: one read |

Paths in this table are starting points. Read the router for the exact ones.

---

## Part 2: Decisions (final)

**D1. The design is the target, the data is real.** Every name, photo, number and review in the design is a sample. None of it goes into the product. A value that does not exist is left out with its label; never show a zero, a dash or an invented number in its place. An empty section is not drawn, except where Part 3 gives it an empty state.

**D2. Privacy rules win over the design.** V5 spec §1.2 and `K_MIN = 5` stay. The design shows some exact numbers that other people may not see. Use these instead:

| In the design | In the product |
| --- | --- |
| "312 delivered" on a creator | `delivered_band`: "100+ delivered"; nothing below 5 |
| "84% of her orders get delivered" | the badge or band the API already gives; otherwise leave it out |
| "88% of parcels delivered" on a shop | `delivered_rate_band`, for example "80–90%" |
| "35 min usual reply" | the badge `FAST_REPLY`: "Replies fast" |
| "৳84,200 paid to creators", "top creator earned ৳5,900", "14 creators", "1 day to ship" | leave out |
| Exact order counts in "Videos that sold" | only posts with 5 or more delivered in 7 days; show the band |

A shop's own numbers on its own Home, and a creator's own on theirs, stay exact.

**D3. A signed-in shop sees rates and channels even while hiring is off.** Today `channel` is null unless `hire_enabled` is on for the creator, so most profiles look empty. Keep `channel` exactly as it is, because installed phone apps read it. Add a new field `profile` with the same content, always filled for an approved creator, and `hire_open: true|false`. Public, logged-out pages do not change.

**D4. Hire only where hiring is open.** The hire panel follows `hires_open` and `hire_open`.
- Open: the button is "Hire {name} for {total}" and goes to the existing `/creators/hire` page with the package chosen.
- Closed: the same panel shows the price and the fee, the main button is "Invite", and nothing says "Hire".
- The three steps ("Pay 10% to book…") describe the coming payment system. Do **not** show them until that system is live. Put the text behind one constant that is off. While hiring is open today, use the protection words the hire page already uses.

**D5. The fee is never written in code.** The design says 15%. The API does the sum (`GET /v1/promotions/quote`, `lib/fees.ts`): it knows the shop's plan, the welcome offer and codes. The fee differs by plan, and the Free fee changes on 1 January.

**D6. "Do they pay on time?"** A strip of the shop's last 12 commission statements: paid within `ON_TIME_DAYS`, or late. Show it only from 5 statements, computed in the nightly job next to `on_time_statements`, stored in the same `params`. Below 5, show only the badge "Pays on time" if there is one. No amounts.

**D7. Profile views.** The creator sees how many shops opened their profile in the last 7 days, from 5 shops up. Shops are not named. The design names them; do not. Under 5, the section shows suggested shops instead, titled "Shops you may like".

**D8. Today cards, version 1**
- One photo, one line (up to 60 characters), an optional second line (up to 140), an optional attachment. No video yet.
- Gone after 24 hours. Up to 3 live per workspace. Only verified workspaces post.
- Kinds. Creator: `FREE_TODAY`, `NEW_WORK`, `OFFER`. Shop: `NEW_PRODUCT`, `NEED_CREATORS`, `BACK_IN_STOCK`, `OFFER`.
- Attachment: a creator attaches one of their own active packages; a shop one of its own live listings. The price shown comes from the attachment, never typed.
- **Sales claims are not typed.** A card like "18 sold from one reel" is made only by the system, from `_post_sold`, and shows the band.
- Words go through `mask_contacts` and the taxonomy's prohibited words; a hit holds the card for staff. Test workspaces see and reach only test workspaces.
- Anyone can report a card. It disappears for them at once. Three different reporters hide it for all until staff decide. The queue is on the existing moderation page and the admin home.
- **Automatic cards** fill the rail while few people post: a creator who became available in the last 24 hours, a post that sold, a creator approved in the last 14 days, a new listing (for creators). They use the profile photo or listing photo and are never stored. Own posts come first. At most 12 cards in all. With fewer than 2 cards, the rail shows only "Show a new product".
- The handle over a card is `--brand` until seen and grey after. "Seen" is kept on the device, not in the database.
- The first tap on a card counts as an open through the existing batched events. No view counts are shown to anyone in version 1.

**D9. Five matches a day.** Fixed per shop and Dhaka day, new at 09:00, from the existing feed. No creator again within 7 days while others are left. Fewer than 5 is fine; the dots show the real number. Skip = the existing "pass", Save and Invite = the existing actions. After the last: "All seen", with tomorrow's time. No countdown, no streak.

**D10. Budget finder.** Input: 1,500 to 50,000 taka, fee included. Answer: up to 3 different creators, each with the package that fits, its total with the shop's fee, and the median views of that platform when an API read them. Flat prices only. Sort by views, then price. Label it "usual views, not a promise". It is free on every plan: do not route it through the advanced filters.

**D11. Photos.** The design stands on good photos. `photo` joins `CREATOR_ITEMS`, so a new creator cannot submit for verification without one. Creators already approved keep their status and see one card on their home asking for it. A creator without a photo gets a calm card: niche colour, initial, no generated ring picture. Never use the sample photos in the product.

**D12. Look**
- Use the existing tokens and `components/ui`. Add a small set of shared pieces (`components/market-v2/`): TodayRail, TodayViewer, CreatorCardV2, MatchDeck, BudgetFinder, ProfileHero, RateList, HirePanel, ReviewBlock. Delete a replaced block only when nothing uses it.
- Orange for the seller, `--studio` purple for the creator: the same components, different tokens.
- Dark text on orange (`--on-brand`), as now. Text contrast at least 4.5:1, touch targets at least 44 px.
- Glass only on the top bar, the phone's bottom bar, the sticky price bar and the viewer. The kit boundary test stays green.
- Motion stops for reduced motion. The viewer has previous, next and close, works with the keyboard (arrows, Escape) and returns focus.
- EN and BN for every string, in the existing string files. The Bangla in the phone pages of the design is approved copy; use it. Platform names stay in English letters.

**D13. Speed.** The API is far from its database. Home may add **one** request before the first scroll: `GET /v1/market/today` returns the Today cards, the 5 matches and the sold videos together, from cache where possible. Everything lower on the page waits for `WhenNear`. The perf tests keep their limits.

---

## Part 3: The screens

Order of sections as in the design. Existing blocks that the design does not show keep their place in the list below; nothing is lost.

**Seller Home** (`01-seller-home`, `phone-01`): greeting with the one most important waiting thing · verification or access card when needed · Today · Creators for you, with niche chips · 5 matches + Budget finder · Videos that sold · Today in your shop (`NeedsToday`) + Creators brought you · Your listings + Workstation · More creators · Know a good creator · setup steps, offers and fee notices as today.
On the phone the matches come right after Today, and creator cards scroll sideways.
A new shop without data sees: greeting, setup steps, Today, matches, creators. No row of zeros.

**Creators** (`02-creators`, `02b-compare`, `phone-02`): the tabs of today (For you, Following, New, Saved, Search all, Shortlists) · Today · format tiles · price hint · chips + sort · cards with one review line and Compare · "Didn't find the right person?". Compare takes up to 3 on the phone and 4 on the web. Filters of today stay, behind a "Filters" button. "Where your ad appears" opens from the format tiles.

**Creator profile** (`03-creator-profile`, `phone-03`): photo, name, availability, bio, badges, facts · Channels with source ("Checked by ecomsbd, 24 Dec" for L1/L2, "Checked by support" for SUPPORT, "Told by the creator, not checked yet" for L0) · Rates · Videos · Reviews · Results · About · People also look at. The hire panel is sticky on the web; on the phone it is a price bar at the bottom. Package terms cover all four pricing models plus commission. The numbers in the panel come from the server's fee calculation, not from the page. Keep the link to the public page.

**Shop profile** (`04-shop-profile`, `phone-04`): cover, logo, name, badges · Open deals with photo and pay · payment strip · Delivery band · Reviews · About. The seller's own `/creators/shop-profile` keeps its form and gets "See it as a creator". Commission deals say "No fee for creators".

**Creator Home** (`05-creator-home`, `phone-05`): greeting · verification, onboarding, photo card when needed · Today (from shops) · money (`MoneyPipeline`) + waiting for you (`ReviewsToWrite` and due work) · Deals that fit · 5 deals a day from the existing opportunities feed · Share and earn · level and rank · profile views or suggested shops · paid briefs and activity as today.

---

## Part 4: Phases

**M1 Backend.** Start with a short map in the ledger: exact routes, files, and what in Part 1 you found different.
1. Migration, the next free number after the head (check other branches first, the payment work may take one): `market_today_cards` (`id`, `tenant_id`, `side`, `kind`, `line`, `text`, `image_key`, `package_id`, `listing_id`, `state` LIVE/HELD/REMOVED/ENDED, `expires_at`, `report_count`, times) and `market_today_reports` (card, reporter, reason; unique per pair). Add columns and tables only.
2. Routes: read (`GET /market/today`), post, end early, report; staff list and decide. Photo upload through `store_image` (`market/listings.py`), JPEG/PNG/WebP, resized to at most 1080 × 1920.
3. Switch `market_today_enabled`, off by default, in the flags admin and `MARKET_KILL_SWITCHES.md`. Off = no rail, no routes; the rest of the redesign works without it.
4. A nightly job deletes cards and photos 48 hours after they end, unless reported and undecided. It needs a runbook and an entry in `capacity/bench.py`. Account deletion and `PRIVACY.md` cover the new tables.
5. Card fields, `profile` and `hire_open` (D3), price range read, budget read, 5 a day, payment strip, profile views, shop deals with photo and pay.
6. Tests: tenancy and test-shop separation, masking, limits, expiry, reports, bands below 5, D3 with hiring off, budget with each plan's fee, number of reads.

**M2 Seller web.** Shared pieces, Home, Creators, compare, creator profile, Today viewer and composer.

**M3 Studio web + staff.** Creator Home, shop profile, creator's composer, photo card, moderation queue and its admin-home entry.

**M4 Phone (Flutter).** The five screens, viewer and composer, with the same routes. Old app versions keep working. Tests at 360 × 800 in EN and BN and with large text.

**M5 Finish.** Full suites once, in CI. Walk every screen on a local stack at 1366, 768, 390 and 360, EN and BN, as: a new shop with nothing, a busy shop, a shop with hiring off, a new creator without a photo, a busy creator. Compare each with `screens/`. Put pictures of the result in the PR. Then ask me in chat for the merge.

---

## Part 5: Working rules

- One branch `market/v2`, one draft PR "Marketplace V2". One commit and push per phase. No merge and no deploy before M5.
- Targeted tests per phase. Each full suite once, in M5. Long output through `tail -n 30`.
- Fields in the API are only added. Never change or remove one.
- The repo is public: no secrets, emails, phone numbers or real shop names. The sample photos stay in `docs/design/`.
- Production is read-only. Migration, merge, deploy and every switch need a clear yes from me in chat, one at a time.
- Ledger: `docs/build/PROGRESS_MARKETPLACE_V2.md`, with Now, Decisions, Log and Operator actions. Update it at every checkpoint.
- Where this file leaves a gap, choose the simplest option that fits the design, write it in Decisions and go on. Stop and ask only if it touches money, privacy or an approved decision.
- End each phase with "Checkpoint saved" and three lines: what works now, what was tested, what comes next. Then stop.

**Release order (M5, after my yes):** backup → migration by hand (it only adds, so the old API keeps working) → web, which must bear an API without the new fields for some minutes → merge, which deploys API and worker → smoke test and a 10-minute watch, as in `docs/runbooks/RELEASE_ORDER.md` → `market_today_enabled` on for test shops → then for everyone, after its own yes. Rollback: the previous web version, then the previous API; the new tables stay.

---

## Prompt A (first session)

```
Read docs/build/MARKETPLACE_V2_PROMPT.md completely. Its decisions are final.
Look at docs/design/marketplace-v2/screens/ and read the HTML of a page when you build that page, not before.
Create the branch market/v2 from the latest main, the ledger docs/build/PROGRESS_MARKETPLACE_V2.md and a draft PR.
Commit the design folder and the brief first. Then do phase M1 only.
Reuse the engines listed in Part 1. Targeted tests only.
No merge, no deploy, no production change. Stop at "Checkpoint saved".
```

## Prompt B (every next session)

```
Read docs/build/PROGRESS_MARKETPLACE_V2.md, then the parts of docs/build/MARKETPLACE_V2_PROMPT.md that the next phase needs.
Continue on the branch market/v2 with the next open phase only. Match the pictures in docs/design/marketplace-v2/screens/.
Targeted tests only. No merge, no deploy, no production change. Stop at "Checkpoint saved".
```
