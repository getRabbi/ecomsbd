# ecomsbd: Ratings and reviews, finished and visible (one prompt)

Checked on main `0cfa399` (2026-12-24). `tests/test_hire_reviews.py` + `tests/test_market_trust.py`: 19 passed.

**A review engine already exists. Do not build a second one.** It has the table `market_reviews`, double-blind writing, tags, Bayesian ratings and forms on web and phone. Users never see it. This prompt fixes that and adds what is missing.

How to use it:
1. Put this file in the repo as `docs/build/REVIEWS_PROMPT.md`.
2. Paste **Prompt A** into Claude Code.
3. After every "Checkpoint saved", start a new session and paste **Prompt B**.

There is one branch and one merge, at the end.

---

## Part 1: What is wrong today

| # | Finding | Where |
| --- | --- | --- |
| F1 | The switch `market_reviews_enabled` is off by default, and no ledger says it was ever turned on in production. While it is off, the hire page shows no review card at all. | `common/feature_flags.py:274`, `lib/hire-review.ts`, `data/hire/review.dart` |
| F2 | "Waiting for your review" lists V5 deals only. A finished **hire** never appears there. | `reviews/service.py` `pending()` |
| F3 | Nobody is asked to review. A V5 deal sends no review notice at all. A hire tells the other side only after one side has written. | `hires/notify.py`, `market/notify.py` |
| F4 | When the second side writes, the first side is told "write yours to read it", although they already wrote. | `hires/reviews.py` `submit()` → `HIRE_REVIEWED` |
| F5 | A creator cannot read a shop's reviews anywhere. They see one number, and only from 5 reviews. | `network_access.py` `_brand_card` |
| F6 | `GET /market/creators/{handle}/reviews` returns review texts for shops, but no screen calls it. | `market_trust.py:341` |
| F7 | The creator profile in the app prints raw codes (`GREAT_CONTENT, ON_BRIEF`) in place of words. | `(seller)/creators/profile/page.tsx`, reviews tab |
| F8 | A hire cancelled after work started can never be reviewed, so a creator who disappears gets no bad review. | `hires/reviews.py` `review_window()` |
| F9 | Nobody can reply to a review, report one or remove one. | missing |
| F10 | Test workspaces count in ratings, and one friendly pair can add unlimited reviews. | `reviews/nightly.py` `ratings()`, `hire_ratings()` |
| F11 | The "is it revealed" rule is copied in at least 6 places, so a removal rule would be missed somewhere. | `nightly.py` ×3, `service.py` ×2, `hires/reviews.py`, `creator_profiles/growth.py` |
| F12 | The phone shows no rating on a shop card and has no screen for anyone's reviews. | `features/network/network_widgets.dart` |

---

## Part 2: Decisions (final)

**D1. One system.** Extend `app/reviews` and `app/hires/reviews.py`. Same table, same tags, same 14-day double-blind window. A review stays final: its author cannot edit or delete it.

**D2. When a review opens**
- V5 deal: unchanged (it ends, or 14 days after its first released or settled commission).
- Hire: when it is settled or decided (unchanged), **and** when it is cancelled after work started (`started_at` is set, state `CANCELLED`, no settlement row). The window then opens at `ended_at`.
- Never for an offer that was declined, expired or withdrawn, or cancelled before work started.

**D3. One "counted review" rule**, written once and used by every rating, list, bar, badge and analytics query. A review counts when all of these hold:
1. it is revealed;
2. staff have not removed it;
3. neither workspace is a test workspace;
4. it is among the 3 newest from that author about that same workspace.

The owner's own "received" and "given" lists still show everything that is revealed. A removed review is marked as removed there.

**D4. Which number people see**
- **Shown average = the plain mean of counted reviews**, one decimal, always with the count: `★ 4.8 (12)`. It then matches the star bars under it.
- The existing Bayesian `rating` keeps its name and meaning. It is used only for sorting, the `min_rating` filter and the `TOP_RATED` badge. The new field is `rating_avg`.
- **Signed-in users see it from the first review.** From 1 to 4 reviews it also carries a "New" chip.
- **Public, logged-out pages stay as they are: from 5 reviews, with stars, tags and month, and no text.** This is privacy invariant §1.2. Do not lower `PUBLIC_MIN_REVIEWS`.

**D5. Who wrote it.** Readers see the kind of author and the month, never a name or a job: "A fashion shop · Dec 2026", "A beauty creator · Dec 2026". The two sides of the deal see each other's name, as today.

**D6. Reply.** The reviewed side may write one reply, at most 300 characters, contact details masked with `mask_contacts`, final, within 30 days of the reveal.

**D7. Report and removal.** Only the reviewed side can report, once, with a reason: `ABUSE`, `PRIVATE_INFO`, `FAKE`, `WRONG_DEAL`. Staff then choose Keep, Hide text (the stars still count) or Remove (nothing counts). A low rating is not a reason for removal, and the admin screen says so. Every decision needs a written reason and is audited. The same decision route can undo an earlier one.

**D8. Notices.** At most 3 requests per side and per job, only while that side has not written, through the existing notification service (quiet hours, daily cap and preferences apply):
1. when it opens (for a hire this is the `HIRE_SETTLED` notice with a new ending; for a deal or a cancelled hire it is a new notice);
2. on day 3;
3. on day 11 ("3 days left").

Then one notice when a review becomes readable, and one when a reply arrives. No notice ever carries the stars or the text.

**D9. The switch.** `market_reviews_enabled` stays the kill switch for writing (reviews, replies, reports) and for review requests. Reading always works. It goes on in production only after the operator says yes in chat, in S4.

---

## Part 3: What the user gets

**Seller and creator, after a job**
- The review card moves to the **top** of the hire page while it can be written. The V5 deal page gets the same card (`GET /market/contracts/{id}/review` exists and is unused).
- Home shows "Reviews to write (n)" on the seller home and the Studio home.
- The Reviews page lists deals **and** hires that are waiting.

**When choosing someone**
- Every creator card and shop card shows `★ 4.8 (12)`.
- A creator's profile has a real Reviews tab. A shop's profile gets the same block, so a creator can check a shop before applying.
- The block shows the average, the count, 5 star bars, the most used tags, then the reviews with text and any reply, 10 at a time.

**Admin**
- `/admin/moderation` gets a third section, "Reviews reported", with Keep, Hide text and Remove. The admin home counts them.

---

## Prompt A: first session

```text
You are working in the ecomsbd repo (FastAPI backend, Next.js web, Flutter phone app).
Read docs/build/REVIEWS_PROMPT.md fully. Parts 1-3 are final decisions: do not reopen
them. If the code contradicts a finding, say so in the ledger and follow the code.

WORKING RULES (credit-safe, one branch, one merge)
- One branch `reviews/all` from the latest main, one DRAFT PR "Ratings and reviews".
  Each phase ends with one commit and a push. No merge and no deploy until S4.
  CI runs on push; read it only in S4.
- Ledger: docs/build/PROGRESS_REVIEWS.md (Now line, decisions, operator actions, one
  log line per session). After each phase update it, write "Checkpoint saved, start a
  new session with Prompt B", and stop.
- Read narrowly: grep and line ranges. Reuse app/reviews, app/hires/reviews.py,
  components/market/TrustViews.tsx, features/market_trust/trust_views.dart and the
  existing notification, audit and moderation code. Never a second system.
- Tests: targeted files only, per phase. Each full suite runs ONCE, in S4. Pipe long
  output through `tail -n 30`.
- UI: EN + BN together, Bangla digits in BN, the glass wrappers on web, GlassCard and
  HirePage on the phone, 360x800, stars readable by a screen reader ("4 of 5").
- OLD PHONE APPS STAY INSTALLED. The released app parses
  `items[].contract_id as String` from GET /market/reviews/pending, so a hire inside
  `items` would crash it. Hires go in a NEW key, `hire_items`. In every existing
  answer only add fields; never remove, rename or null one.
- The repo is public: no secrets, shop names or shop counts in commits or the ledger.
  Production is read-only until the S4 merge.

PHASE S0 - Map (no code)
1. Production, read-only: the global value of `market_reviews_enabled` (row or no
   row), and how many reviewable jobs exist now (contracts inside their window,
   settled hires, hires cancelled after work started). Counts go to the operator in
   chat only. If you have no production access, ask the operator to read the switch
   at /admin/flags, and go on.
2. Code: every read of `market_reviews`; every place that shows a rating (web, phone,
   public pages, admin, analytics); the latest migration head; whether another open
   branch adds a migration.
3. Commit the ledger. Checkpoint.

PHASE S1 - Backend
1. Migration (next free revision after the head), expand-only, on `market_reviews`:
   reply_text (300), reply_masked, reply_at, reply_user_id, report_reason,
   report_note (300), reported_at, moderation_state (VISIBLE | TEXT_HIDDEN | REMOVED,
   default VISIBLE), moderated_at, moderated_by, moderation_note. Index the open
   reports. On `market_public_creators`: rating_avg. The downgrade works.
2. app/reviews/counted.py: the ONE rule of D3, as a reusable SQLAlchemy subquery
   (row_number per author and reviewed workspace; works on SQLite and PostgreSQL).
   Move ratings, hire_ratings, growth._said_late, hire_record, about_creator and the
   analytics average onto it. Add a grep test: outside app/reviews nobody reads
   `revealed_at` or `reveal_due_at`, except the write path in app/hires/reviews.py.
   An owner's own lists use the reveal rule, not the counted rule.
3. summary(workspace, side) -> {rating_avg, count, bars: {5..1}, top_tags, is_new},
   from counted reviews, live from the database for one workspace. Nightly stats store
   rating_avg next to rating for the cards. The public projection carries rating_avg
   only from PUBLIC_MIN_REVIEWS; hire_record gets it too.
4. review_window: open for a cancelled-after-start hire (D2). A later settlement or
   dispute decision never reopens a window in which a review was written.
5. pending(): add `hire_items` (hire_id, title, counterpart, opens_at, closes_at, tags
   from HIRE_TAGS). Add GET /market/reviews/count -> {pending} for the home screens.
6. Reading, 10 a page with a stable cursor, gated by the browse dependencies that
   already exist and rate-limited like the profile route:
   - GET /network/creators/{handle}/reviews (SellerBrowse): summary + items;
   - GET /network/brands/{shop_id}/reviews (CreatorBrowse): summary + items.
   An item has stars, tags, text, month, author_kind (category or niche), work (DEAL |
   HIRE) and reply. Never a name, an id of the author, a job title or a full date.
   Keep GET /market/creators/{handle}/reviews working on the same service.
   Test workspaces: hidden from real users, visible to test users, as profiles are.
   Every card that has `rating` for a signed-in reader also gets rating_avg and
   reviews. Load them in one query per page, never one per card.
7. POST /market/reviews/{id}/reply and /report (D6, D7), for deals and hires, by the
   reviewed side only, on revealed reviews only. A third workspace gets 404. The
   author sees the reply. New error codes have EN + BN texts.
8. Admin: GET /admin/market/reviews/reported and POST
   /admin/market/reviews/{id}/decide {decision: KEEP | HIDE_TEXT | REMOVE | RESTORE,
   reason}, with MARKET_MODERATE, an audit row, and a refresh of the workspace's
   public projection. Add "reviews" to the counts in app/admin/home.py.
9. Notices (D8):
   - A daily job `reviews_due` at 11:00 Dhaka, in keyset chunks, sends only the newest
     step that is due, with a dedupe key per job, side and step. The first run after
     the switch goes on must not send a backlog.
   - Fix F4: when both have written, the first writer gets "Both reviews are in. You
     can read them now." Update the assertion in test_hire_reviews.py.
   - V5 deals get the same notices as hires. Each opens the exact deal or hire.
   - A review shown because the window closed: the nightly reveal tells its owner once.
   - Runbook docs/runbooks/reviews_due.md, like the other jobs.
10. Account deletion also clears reply_text the workspace wrote and report_note.
11. Targeted tests: the counted rule (4th review of a pair, test workspace, removed,
    text hidden, not revealed); average vs bars vs count agree; cancelled before and
    after start; pending with both kinds AND the old `items` shape unchanged; reply and
    report by each side, a stranger, twice, before the reveal, after 30 days;
    moderation and RESTORE; each reminder once and none after writing; the public
    answer never shows a count below 5, a text or a reply; the deletion path. Plus
    test_hire_reviews, test_market_trust, test_market_supply, test_market_retention,
    test_notifications and the migration round trip.
Commit. Checkpoint.

PHASE S2 - Web
1. Shared pieces in TrustViews.tsx: RatingBadge "★ 4.8 (12)" + New chip, RatingSummary
   (average, bars, top tags), ReviewsBlock (10 + "Show more"), ReplyForm, ReportForm.
   Tags always go through the translated words (fixes F7), numbers through the locale.
2. Writing:
   - HireDetail: HireReviewCard is first while it can be written, else where it is.
   - The V5 deal detail, both sides: the same card from /market/contracts/{id}/review.
   - PendingReviews shows `items` and `hire_items`, soonest to close first.
   - The star buttons are at least 44 px. The form says once, before Send, that a
     review is final and stays hidden until both have written or 14 days pass.
3. Reading:
   - (seller)/creators/profile: the Reviews tab uses the new route. The tab also works
     for a creator who has no hires channel.
   - (studio)/studio/brands: RatingBadge on the cards; the shop profile gets
     ReviewsBlock above its open deals.
   - RatingBadge on CreatorCards, explore, compare, bids and applications.
   - Public pages: rating_avg in place of rating. Nothing else changes there.
4. Finding it: "Reviews" in the seller's network menu next to the shop profile, and a
   "Reviews" tab in the Studio profile section (new page /studio/reviews; the Level
   page keeps the level and links to it). A home row "Reviews to write (n)" through
   needsToday in lib/seller-overview.ts and in StudioHomeBlocks, only when n > 0.
5. Received reviews: Reply and Report. A removed or text-hidden review says so.
6. /admin/moderation: the "Reviews reported" section with ReasonAction and the line
   "A low rating is not a reason to remove a review."
7. Targeted node tests for the new lib code; typecheck; lint. Commit. Checkpoint.

PHASE S3 - Phone
1. Models: PendingReviews reads `hire_items`; TrustReview reads reply and moderation.
   All new fields are nullable, because the API may be older than the app.
2. HireReviewCard first while it can be written; the same card on the deal screen.
   PendingReviewsCard lists both kinds.
3. A ReviewsScreen (summary, bars, list, paging) for a creator and for a shop, opened
   by tapping the rating on the creator card and on the shop card in BrandsScreen.
   Both cards show the rating.
4. Reply and Report on received reviews. "Reviews to write (n)" on seller_phone_home
   and studio_phone_home, only when n > 0.
5. Notices open the exact hire or deal.
6. `flutter analyze` + the touched test files, with one 360x800 BN test per new
   screen. Commit. Checkpoint.

PHASE S4 - Check, merge, release
1. Rebase on main. If another branch took the revision, renumber: one alembic head.
2. Each full suite ONCE: backend pytest on PostgreSQL + the alembic round trip; web
   typecheck, npm test, next build, OpenNext dry run; flutter analyze, flutter test.
3. Walk it on a local stack, EN and BN, web at 1366 and 360: hire and deal → both
   review → both can read → reply → report → admin removes → the average, the bars and
   the count all change. Then a hire cancelled after start, with one review only.
4. Docs: V5 spec §3.12 (a dated note with D2-D8), MARKET_KILL_SWITCHES.md, the support
   playbook ("Someone wants a review removed"), and the review lines in
   docs/legal/V5_CREATOR_TERMS_DRAFT.md and the two privacy addenda (reply, report,
   what staff may remove). Those stay drafts for the lawyer.
5. Tell the operator in chat what will change and wait for a clear yes. Then: merge the
   one PR, run the migration once before the new image serves, deploy API + worker +
   web, and watch for 10 minutes.
6. Ask separately: "Turn on market_reviews_enabled for everyone?" Only after a yes, set
   the global row through the audited admin route.
7. Live check with the test shop and the test creator: start a deal, end it, review
   from both sides. Real users must not see it, and no real rating may change.
8. Close the ledger. Operator actions: the new Android build, the lawyer's look.

REPORT per phase, 6 lines at most: the commit; what changed; the targeted tests; any
finding that was wrong; operator actions; next.
Start with S0.
```

---

## Prompt B: every next session

```text
Continue the ecomsbd reviews work on branch reviews/all. Read
docs/build/PROGRESS_REVIEWS.md (Now line and decisions), then in
docs/build/REVIEWS_PROMPT.md only Part 2, the WORKING RULES and the current phase.
Do that phase, commit, push, checkpoint, stop. Report in 6 lines.
```

---

## Texts to use (EN / BN)

| Key | EN | BN |
| --- | --- | --- |
| Hire settled, new ending | See what was paid, then rate {who}. | কত দেওয়া হলো দেখুন, তারপর {who}-কে রেটিং দিন। |
| Request | How was it working with {who}? | {who}-এর সঙ্গে কাজ কেমন হলো? |
| Request, body | {job}: give stars. It takes one minute. | {job}: তারা দিয়ে জানান। এক মিনিট লাগবে। |
| Last request | 3 days left to review {who} | {who}-কে রিভিউ দেওয়ার আর ৩ দিন বাকি |
| Both written | Both reviews are in. You can read them now. | দুই পক্ষই রিভিউ দিয়েছেন। এখন পড়তে পারবেন। |
| Shown after 14 days | You have a new review: {job} | আপনি নতুন রিভিউ পেয়েছেন: {job} |
| Reply arrived | {who} replied to your review | {who} আপনার রিভিউর উত্তর দিয়েছেন |
| Home row | Reviews to write ({n}) | রিভিউ দেওয়া বাকি ({n}টি) |
| New chip | New | নতুন |
| No reviews | No reviews yet | এখনো কোনো রিভিউ নেই |
| Before Send | A review is final. It stays hidden until you both write one, or 14 days pass. | রিভিউ পরে বদলানো যায় না। দুই পক্ষ লিখলে বা ১৪ দিন পার হলে তবেই দেখা যাবে। |
| Reply | Reply once | একবার উত্তর দিন |
| Report | Report this review | এই রিভিউ নিয়ে অভিযোগ করুন |
| Text hidden | ecomsbd hid this text. | ecomsbd এই লেখাটি লুকিয়েছে। |
| Removed | ecomsbd removed this review. It does not count. | ecomsbd এই রিভিউটি সরিয়েছে। এটি রেটিংয়ে ধরা হয় না। |
