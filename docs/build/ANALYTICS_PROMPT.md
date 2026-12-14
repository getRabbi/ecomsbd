# ecomsbd — Seller Analytics + Matching feeds (checked 2026-12-15 on main c63765c)

Put this file at `docs/build/ANALYTICS_PROMPT.md` (it replaces the earlier Analytics-only
version). Put `SellerAnalytics.dc.html`, `SellerFeed.dc.html` and `CreatorFeed.dc.html` in
`docs/design/network-first/`. They are the approved screens: read them for layout, copy and
behaviour. They are canvas source; read them, do not open them in a browser. Their names and
numbers are made up.

**Start only after Listings L-5 is released** (the ledger's L-5 row is done). If L-5 is not
done, finish L-5 first, exactly as already approved, then go on.

Ledger: `docs/build/PROGRESS_NETWORK_GLASS.md`, new table "Analytics + Matching" A-1…A-5.
Still apply:
- sections 0, 2, 3 and 4 of `NETWORK_GLASS_PROMPT.md`;
- decisions R1–R5 of `FIXES_R2_PROMPT.md`;
- decisions L1–L12 of `LISTINGS_PROMPT.md`.

## What the operator wants

1. **Analytics:** a sidebar page where a seller sees what results each creator brings, and the
   overall results, with charts. It must allow deep analysis and still be clear at a glance.
2. **Matching (ML + AI), like a social feed (Facebook, X):**
   - Sellers see creator profiles matched to what they sell.
   - Creators see shops, listings, new products and paid work matched to them.
   - The goal is much more engagement on both sides, and more sales for both.

## Part 1 — Analytics

### What already exists (reuse; do not rebuild)

- Home's "How creators are doing" card: `GET /market/seller/overview?days=7|30`
  (`api/v1/market_overview.py`). It returns orders, delivered, delivery rate, commission to
  pay, the previous period, a series, the best creator and the top 4.
- From L-1 (B4/B5): `GET /market/listings/{id}/creators` and
  `GET /market/listings/{id}/performance`.
- `MarketOrderAttribution`, one row per creator order:
  - who and what: seller, creator, contract, listing;
  - how: method (CODE, LANDING, REF_LINK, SELLER_TAG, CLAIM);
  - state: status, `last_consignment_status`;
  - for figures: `order_created_at`, district, `item_revenue_paisa`.
- `MarketCommission`: commission and bonus, with a state.
- Clicks:
  - `MarketTrackingLink` keeps the totals (`clicks_total`, `clicks_human`).
  - `MarketLinkClick` has one row per click (`is_bot`, `referrer_host`, `vid_hash`,
    `ip_hash`, `clicked_at`). These rows go after `MARKET_RETENTION_CLICK_DAYS`.
- `MarketContractPost`: each post's platform and `posted_at`.
- Reviews and trust (`market_trust.py`), statements (`market_money.py`) and deal threads.
- Charts are hand-made SVG on web (for example `components/market/MonthlyBars.tsx`) and
  CustomPainter on Flutter. **Add no chart library.**

### Decisions A1–A16 (final)

- **A1 Place.** The sidebar item "Analytics" goes right under Home in the network nav
  (`NETWORK_NAV`, first group), at route `/analytics` in the `(seller)` group.
  - Other ways in: ⌘K; Home's "How creators are doing" card ("See all →"); the listing page's
    Performance tab (opens Analytics filtered to that listing).
  - It is never in the Workstation nav. The Workstation keeps `/insights`.
- **A2 One set of definitions, used everywhere.** Home overview, listing page, Analytics and
  the CSV all use them, from one backend module (for example `app/market/analytics.py`).
  - Which orders count: by `order_created_at`, in Asia/Dhaka days, ACTIVE attributions only.
  - Order states:
    - Delivered = DELIVERED or PARTIAL_DELIVERED.
    - Returned = RETURN_REQUESTED, RETURNING or RETURNED.
    - Finished = delivered + returned. Every other order is "on the way".
    - An order cancelled before dispatch is shown as its own small count, outside the rate.
  - **Delivery rate = delivered ÷ finished**, so new orders do not pull it down. Home's
    overview changes to this too; update its tests.
  - Money:
    - Sales = `item_revenue_paisa` of delivered orders.
    - Commission = commission + bonus on those orders, not VOID. It is tied to the order's
      date, not the commission's, so every ratio compares the same orders.
    - "৳ back per ৳1" = delivered sales ÷ commission.
    - "Cost per delivered order" = commission ÷ delivered.
  - Clicks:
    - Count human clicks only (`is_bot` false).
    - "People who clicked" = distinct (`vid_hash`, else `ip_hash`) per Dhaka day.
    - Show how many bot and preview clicks were left out.
    - When a period reaches past click retention, the clicks line says "since <date>".
  - Change vs the previous period of the same length:
    - Green when the change is good for the seller, red when it is bad. Lower commission or
      cost is green.
    - When the previous value is 0, show "New", never a percentage.
- **A3 Periods and filters.**
  - Period: 7, 30 or 90 days (default 30). Listing filter: default all.
  - Both are kept in the URL (`?days=30&listing=<id>`), so Back and shared links work.
  - A Download CSV button.
- **A4 "The short answer" comes first** (the dark card).
  - Up to 3 plain sentences, each with one action link, chosen by rules on the server.
  - The server returns `{code, params, action}`; the client words it in EN/BN from i18n keys.
  - Rules, in this order, each with the minimum it needs:

    | Rule | Needs | Action |
    |---|---|---|
    | Top creator's share of sales | ≥ 10 orders in the period; share ≥ 30 % | Invite similar creators |
    | Code vs link delivery gap | ≥ 10 finished each; gap ≥ 8 points | Brief tip |
    | Best day and time to post | ≥ 20 orders | Message creators |
    | A district with high returns | ≥ 8 finished; ≥ 10 points under average | Courier or advance tip |
    | A creator to check | ≥ 5 finished; rate < 75 % | Open the creator |
    | A creator gone quiet | orders before, none in 14 days, contract active | Message |
    | A rising creator | orders up ≥ 50 % on ≥ 5 orders | Invite to another deal |

  - Fewer than 10 orders in the period: show one line instead, "too few orders for a clear
    answer yet", with "See 30/90 days".
  - Never a made-up or generic tip.
- **A5 KPI row:** 6 cards, each with its change and a small trend line.
  - The cards: sales from creators; delivered orders (plus "N on the way"); delivery rate;
    commission (paid and due); ৳ back per ৳1; cost per delivered order.
  - Under the delivery rate, "Your other orders: X %" appears only when the shop has ≥ 10
    finished non-creator orders with a courier status. Otherwise it is hidden.
- **A6 Main chart** with a toggle:
  - Orders: stacked delivered / returned / on the way.
  - Sales.
  - Commission.
  - One bar per day for 7 days; one bar per week for 30 and 90 days.
- **A7 Funnel "From click to delivery":**
  1. People who clicked.
  2. Orders, as a % of clicks. Codes count even without a click.
  3. Delivered, as a % of finished orders.
  4. Returned (no commission is paid on these).

  The bot line goes under the funnel.
- **A8 Creators table.**
  - Columns: creator (avatar, platform, code), posts, clicks, orders, click → order,
    delivered %, returned, sales, commission, ৳ back per ৳1. Sortable; default sort by sales.
  - Quality chip, same rules as the canvas, checked in this order:
    - Too early: fewer than 5 orders.
    - Check returns: rate < 75 %.
    - Star: rate ≥ 85 % and orders ≥ the median of creators with ≥ 5 orders.
    - Promising: rate ≥ 85 % and orders below that median.
    - Steady: everything else.
  - Clicking a row opens the creator panel under the table. It shows:
    - orders per day for 30 days, with ▲ on the days they posted;
    - one line of story, only when true and only at ≥ 3 orders (for example "The Facebook
      post on 12 Dec brought 9 orders in 2 days");
    - their top 3 districts, how their orders came, and your rating of them;
    - actions: Message, Invite to another deal, See their orders. "See their orders" goes to
      the network's "Orders from creators" view (Deals) filtered to this creator, never to
      the Workstation.
  - On phones and small screens: cards instead of the table.
- **A9 "Who to give more to" quadrant.**
  - Axes: orders across; delivery rate up (60–100 %). Circle size: commission.
  - Divider lines at the median and at 85 %.
  - Quadrant labels: Stars, Promising, Check returns, Quiet.
  - Creators with fewer than 5 orders are empty circles. Clicking a circle opens the same
    creator panel.
  - Accessible: `role="img"` with a text summary; the table holds the data.
- **A10 "Where sales come from"**, three tabs:
  - Platform. From the post's platform; else from the click's `referrer_host` (Facebook,
    TikTok, Instagram, YouTube, Other). A code with no click goes to the creator's main
    channel.
  - How: code, link, added by you (SELLER_TAG), creator claim approved (CLAIM).
  - District. Top 5 plus Others, each with its delivery rate (shown only at ≥ 5 finished).
    Add one plain note when a district returns more.
- **A11 "When your buyers order":** a heatmap of 7 days (Saturday first) × 5 time slots, in
  Asia/Dhaka time. One sentence names the best slot, only at ≥ 20 orders.
- **A12 "Your listings" table:** creators, orders, delivered %, sales, commission, ৳ back per
  ৳1. A row opens the listing page.
- **A13 "What creators say about you":**
  - your rating and review count (revealed reviews only);
  - statements paid on time (x of y);
  - median first reply to creators;
  - disputes, and how many are solved;
  - 2 recent review lines.

  Each line shows only if its data exists. Never a placeholder number.
- **A14 Empty state** (the seller has never had a creator order):
  - the 3 steps (post a listing, invite creators, share the deal page), with the next step
    highlighted;
  - dashed outlines of what will appear;
  - no sample numbers.
- **A15 CSV:** one row per creator order in the period and filter. Columns: date, order
  number, listing, creator, code, how, district, status, sale, commission. No customer name,
  phone or address.
- **A16 Everywhere:**
  - EN + BN; works at 360 px; real numbers only.
  - The same permission as the overview (`MARKET_VIEW`).
  - Only the seller's own rows (`seller_tenant_id`), inside the same tenancy rules as
    `market_overview.py`.

## Part 2 — Matching feeds (ML + AI)

### What already exists (V5 discovery engine, `backend/app/discovery/`; reuse, do not rebuild)

- **Creator feed** (`feed.py` `FeedService`, surfaces for_you / trending / new / following):
  - Candidate generators: following, co-take, embedding (IVF index), niche, trending, fresh.
  - Filters: eligibility.
  - Ranking:
    - Stage A: a Bayesian ranker (`scoring.py`) that weighs creator earnings and seller
      value.
    - Stage B: learned heads open / take / sales (`learned.py`, `train.py`). They move
      SHADOW → INTERLEAVE → ACTIVE with automatic rollback (`ranker.py`).
  - Re-ranking (`rerank.py`): MMR, caps, exploration slots with propensities, and a boost
    for new listings.
  - Reason chips (`chip_text`) and a cache of the top 100.
- **Seller side** (`recommend.py`):
  - recommended creators per listing:
    `R(u|l) = p_take · s · Md · Q_creator · G_load · L_level`, then MMR;
  - lookalike creators; invite top N.
  - Endpoints already in use: `/creators/recommended`, `/creators/lookalike`,
    `/creators/{handle}/similar`, `/creators/explore`, `/creators/spotlight`,
    `/creators/leaderboards`, shortlists, `/follows`, `/saved`, `/search`.
- **Events** (`events.py`, `actions.py`):
  - Client events: impression, open, dwell, share, copy.
  - Action events: save, hide, take, apply, follow.
  - Server events: link_click, order_attributed, delivered, returned, commission_released,
    review_submitted.
- **AI** (`embeddings.py`, `vectors.py`, `index.py`):
  - Embeddings come from Cloudflare Workers AI bge-m3, which handles Bangla and English.
    They are stored as 128-d sketches.
  - It has a daily budget and a degraded mode based on categories.
  - Entities: LISTING, CREATOR_PROFILE, CREATOR_INTEREST, CATEGORY.
  - Nightly neighbours and co-take run in `index.py`.
- **Notifications:** new-match pushes and the digest (`notify.py`).
- **Testing tools:** an offline simulator (`sim.py`, `hire/sim.py`) and admin endpoints
  `/models`, `/funnel`, `/experiments`.
- **Flags:**
  - `market_embeddings_enabled` needs `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_AI_API_TOKEN`.
  - `market_learned_ranker_enabled`.
  - `market_digest_enabled`.
- **Follows:** `MarketFollow` is tenant → followee tenant. Today creators follow sellers.
- **Web:** `components/market/StudioFeed.tsx`, `components/network/RecommendedCreators.tsx`,
  `useDiscoveryEvents.ts`, `lib/discovery.ts`.
- **Flutter:** `data/market/discovery.dart`, `features/market_seller/discover_creators.dart`.

### The gaps (root causes)

- G1 Sellers have no feed. Recommendations exist only per listing, inside the listing or the
  Recommended tab, so a seller never "scrolls" creators.
- G2 The creator feed holds listings only. It has no shops to follow, no "new from shops you
  follow", and no paid work (V6).
- G3 Seller actions (invite, save, message, pass) do not feed learning. Only creator-side
  heads exist.
- G4 Sellers cannot follow creators. There is no "Not interested" (with reason) for creators
  on the seller side.
- G5 There is no SHOP embedding. A seller with no listing gets no matches.
- G6 The cards do not explain themselves enough ("Why this?"). There is no profile-completeness
  push, although completeness is what makes matching better.

### Decisions M1–M12 (final)

- **M1 Placement, with no new nav items.**
  - Seller: **Creators** (`/creators/explore`) opens on a feed.
    - Tabs: For you · Following · New creators · Saved.
    - "Search all" keeps the existing grid with its filters and shortlists.
    - The Recommended tab folds into For you, then redirects to it.
  - Creator: **Opportunities** opens on a feed.
    - Tabs: For you · Following · New · Paid work · Saved.
    - "Browse all with filters" is the L-3 grid.
  - Seller Home and Studio Home each show the top 3 with "See all".
  - The phone app has the same feeds.
  - Layout as `SellerFeed.dc.html` and `CreatorFeed.dc.html`: one feed column, a right
    rail, and more loading on scroll (page 20, cursor).
- **M2 Creator feed with mixed kinds.** Extend `FeedService` with `item_kind`: deal (listing),
  new-from-followed (a listing of a followed shop that went live), shop (a "Shops you may like"
  carousel) and paid_work (V6).
  - Each kind is ranked on its own, then blended by slot rules:
    - at most 3 Following items in the top 10 of For you;
    - one shop carousel per 8 items;
    - at most one paid-work card per 6 items.
  - Shop score = mean of that shop's top-3 live-listing scores for this creator × trust,
    excluding shops already followed.
  - Paid work while V6 is off: the card shows "Early access", and its button records interest
    only (an action event). It never errors.
  - Events and samples carry `item_kind` (default listing).
- **M3 Seller feed (new `SellerFeedService`).** Built from `recommend.py`, not a second engine.
  - Candidates, at most 400: across the seller's live listings, the union of:
    - niche match;
    - nearest sketches to each listing and to the SHOP sketch;
    - best delivered record;
    - lookalikes of the seller's top 2 creators;
    - followed creators;
    - new creators (onboarded in the last 14 days).
  - Score = max over listings of `R(u|l)`. That listing becomes the card's default
    "Invite to <listing>".
  - Then MMR across niches, and exploration slots for new creators (Thompson sampling, with
    logged propensity, like `rerank.py`).
  - Fairness: `G_load` also caps how often one creator is shown across all sellers per day.
  - Filters: verified (R3), onboarded, not self, not hidden by this seller, not already on
    that listing, is_test only shown to test viewers.
  - Card kinds, each from real data only:
    - Best match.
    - A post that sold: the creator's own post with ≥ 5 delivered orders within 7 days of it.
      Never name the other shop.
    - Like your best creator (lookalike).
    - New on ecomsbd.
    - Following activity.
  - One benchmark card per 10 items: the commission range in the seller's category. It is
    shown only when ≥ 5 shops are behind it, and no shop is named.
  - A seller with no listing still gets a feed, matched by SHOP and products (M9). The invite
    button then reads "Post a listing to invite".
  - Cache the top 100 per seller and surface, like `FeedService`.
- **M4 Every card explains itself:** 1–3 reason chips, plus a "Why this?" panel with 2–3 plain
  reasons from the real features (match %, district overlap, delivered-rate rank, follows,
  similar to …). EN/BN from codes, like `chip_text`.
- **M5 The learning loop on both sides.**
  - Seller surfaces: seller_for_you, seller_following, seller_new, seller_home.
  - Seller actions (invite, save, message, follow, hide) are recorded the way `actions.py`
    does it. Client events (impression, open, dwell) come through `useDiscoveryEvents` and the
    Flutter equivalent.
  - Write training samples for two seller heads with the same pipeline:
    - "invite" (label: the invite was accepted);
    - "seller_sales" (label: delivered orders from that creator within 30 days).
  - `train.py` trains them only when ready (≥ 2,000 positives and 14 days). They go through
    SHADOW → INTERLEAVE → ACTIVE like the creator heads. Until then, Stage A serves.
  - Success is judged by **delivered orders per 1,000 impressions** on both sides, never by
    clicks alone.
- **M6 "Not interested" on both sides,** with an optional reason and Undo.
  - Creator reasons: the existing `HIDE_REASONS`.
  - New seller reasons: NOT_MY_PRODUCT, TOO_SMALL, FAR_FROM_MY_BUYERS, ALREADY_WORK_WITH.
  - A hidden item never comes back for 90 days, and similar items are demoted.
- **M7 Follow both ways.** Sellers can follow creators, using `MarketFollow`
  (tenant → followee) if it allows that cleanly; otherwise one additive migration.
  - A seller's Following tab shows the posts and new deals joined by the creators they
    follow.
  - Each side sees "N follow you".
- **M8 Profile completeness** ("Matches get better when…") on both feeds' right rails.
  - The seller's meter is the shop profile fields (a70001: logo, cover, about, category,
    links, city).
  - The creator's meter is profile fields plus at least 2 posts.
  - The meter counts real fields only; it is not a game.
- **M9 AI.**
  - Add a **SHOP** embedding entity: shop about, category, and the names and descriptions of
    the seller's products. It goes through the same budget and the same degraded mode.
    `entity_type` is String(16), so this needs no migration.
  - Re-embed when a shop profile, listing or creator profile changes, debounced.
  - Text is only ever embedded; it is never sent to a model that acts on it (invariant 9).
- **M10 Notifications** (through `notify.py`, behind `market_digest_enabled`; quiet hours
  21:00–09:00; at most 1 a day for each person).
  - Sellers: "3 new creators match your deals" (daily digest).
  - Creators: the existing new-match push and digest, now including shops they follow.
- **M11 Honesty and safety:**
  - Every number is real. "Places left" appears only when `max_creators` is set. No fake
    urgency and no fake activity.
  - Benchmarks are k-anonymous (≥ 5 shops).
  - No buyer name, phone or address is ever a feature.
  - is_test is hidden from real users.
  - Verified only (R3).
  - Self-deals are never shown.
- **M12 Measure.**
  - Extend the admin `/funnel` to the seller surfaces.
  - Each week, add one line to the ledger with these numbers for both sides: impressions →
    opens → invite or take → accepted → delivered, and delivered per 1,000 impressions.
  - Before release, run `sim.py` (and a seller-feed version of it) to check that new creators
    and new listings get their guaranteed exposure. No creator may take more than 10 % of a
    seller's top-20 impressions across sellers.

**Flags:** change none. Report the state of `market_embeddings_enabled`,
`market_learned_ranker_enabled` and `market_digest_enabled`, and what each adds. The operator
decides. Everything above must work with all three off: Stage A, the degraded mode, and no
digest.

## Backend (allowed changes, only these)

- **B1** `app/market/analytics.py`: the definitions in A2. The overview, the listing
  creators/performance endpoints and the new endpoints all use it.
- **B2** `GET /market/seller/analytics?days=7|30|90&listing_id=`: one read with KPIs (current
  and previous), series, funnel, creators (with quadrant values and chip), splits, heatmap,
  listings, feedback and insights.
  - Aggregate in SQL (GROUP BY); no per-row Python loops over thousands of rows.
  - Cache for 5 minutes in Redis, keyed by tenant, days and listing.
  - Target: p95 under 800 ms for a seller with 5,000 creator orders. Seed that in a test and
    check the query plan.
- **B3** `GET /market/seller/analytics/creators/{creator_tenant_id}?days=`: the creator panel.
- **B4** `GET /market/seller/analytics/export.csv?days=&listing_id=`: streamed.
- **B5** `item_kind` on the creator feed, events and samples; the shop, new-from-followed and
  paid-work kinds; the blending rules (M2).
- **B6** `SellerFeedService` and `GET /v1/discovery/seller/feed?surface=&cursor=`, plus seller
  actions (invite, save, follow, hide with reason, undo) (M3, M6, M7).
- **B7** Seller-side events, samples and the "invite" and "seller_sales" heads in `learned.py`
  and `train.py` (M5).
- **B8** SHOP embeddings and re-embedding on change (M9). Seller digest (M10). `/funnel` for
  seller surfaces (M12).
- **B9** Migrations: only additive and only if needed. For example, an index on
  (`seller_tenant_id`, `order_created_at`) if EXPLAIN shows a sequential scan, or a follow
  table if `MarketFollow` cannot model seller → creator. Use one migration with the next free
  id after `a71001`.
  - With a migration: the manual release (pause auto deploy, migration first).
  - Without one: merge normally.

Anything else missing goes in the ledger; do not build it.

## Phases (one run; do not stop between phases)

- **A-1 Analytics backend:** B1–B4 with tests. The tests cover:
  - each definition;
  - the period edges in Dhaka time;
  - previous = 0 → New;
  - each insight threshold, just under and just over;
  - the quality chips;
  - the CSV holding no personal data;
  - another seller's rows never leaking.
- **A-2 Matching backend:** B5–B8 (and B9 if needed) with tests. The tests cover:
  - the blending slot rules;
  - the seller feed's filters (verified, self, hidden, is_test, already on the listing);
  - exploration propensities logged;
  - reasons coming only from real features;
  - k-anonymity of benchmarks;
  - hide → 90 days;
  - follows both ways;
  - SHOP embedding in degraded mode;
  - seller heads not served until ACTIVE;
  - the simulator check from M12.
- **A-3 Web:**
  - The Analytics page (A1–A16).
  - The seller Creators feed and the creator Opportunities feed (M1–M8), as the canvas shows.
  - Home top-3 blocks on both sides, and ⌘K entries.
  - Impressions only when ≥ 50 % of a card is visible for ≥ 1 s (the existing hook).
  - Check that static `/analytics` is not caught by `shell-routes.mjs`,
    `workspace-routes.mjs` or a `[...section]` catch-all.
  - Charts are small SVG components with a title and a text summary.
  - Fetch on the client; keep server rendering light for the 10 ms Workers CPU limit.
- **A-4 Phone (Flutter):**
  - The Analytics screen in `market_seller`:
    - short answer;
    - KPI cards, 2 per row;
    - main chart;
    - creator cards (tap → creator panel);
    - the Where and When sections.
  - Both feeds, with the same tabs, actions, "Why this?" and Not interested.
  - Impressions through the same events.
  - CustomPainter charts. EN + BN at 360 px, no overflow.
- **A-5 Finish:**
  1. Full suites once.
  2. Release:
     - With a migration: the manual procedure, migration first.
     - Without one: the normal merge and deploy.
  3. Smoke test, then a 10-minute watch. The pre-approved rollback rule applies.
  4. Signed-in screenshots with the saved test seller and test creator, at 360 and 1440 px,
     in EN and BN:
     - Analytics, with data and in the empty state;
     - both feeds;
     - Not interested;
     - Why this?
  5. Report the three flags' states.

Credit rules:
- Read narrowly.
- Run targeted tests per phase.
- Take screenshots only of the changed screens.
- After each phase, update the ledger and go on.
- If your context is compacted, re-read the ledger and continue from the Now line.

Production approvals for A-5: the same as the operator gave for L-5, for this release only:
- pg_dump and a migration, only if B9 adds one;
- deploys, and resuming auto deploy;
- walks on is_test accounts.

Any other production write, any flag change, or any database downgrade needs his OK in chat.

Stop and ask ONLY if:
- the saved test sign-ins are missing;
- a change needs a decision not written here;
- a release rollback happened.

## Prompt (paste once)

```text
Read docs/build/ANALYTICS_PROMPT.md fully, then sections 0, 2, 3 and 4 of
docs/build/NETWORK_GLASS_PROMPT.md. If Listings L-5 is not released yet, finish it first
exactly as already approved. Then add an "Analytics + Matching" table A-1…A-5 to
docs/build/PROGRESS_NETWORK_GLASS.md and do A-1 to A-5 in order in this one run without
stopping between phases, merging each phase PR when CI is green, as the file says. Stop only
for the three reasons the file lists. At the end report in 12 lines: each decision A1–A16 and
M1–M12 done or not and where it shows, whether a migration was needed, the release versions,
the three flags' states, and anything I must do.
```