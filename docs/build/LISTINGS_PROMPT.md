# ecomsbd — Listings, Upwork/Fiverr-style (checked 2026-12-14 on main a223ec8)

Put this file at `docs/build/LISTINGS_PROMPT.md`. Put `ListingNew.dc.html`,
`ListingSeller.dc.html` and `DealCreator.dc.html` in `docs/design/network-first/`. They are
the approved screens: read them for copy, layout and behaviour (they are canvas source; read
them, do not open them in a browser). Sample names and numbers in them are made up.

Ledger: `docs/build/PROGRESS_NETWORK_GLASS.md`, new table "Listings" L-1…L-5.
Sections 0, 2, 3 and 4 of `NETWORK_GLASS_PROMPT.md` and decisions R1–R5 of
`FIXES_R2_PROMPT.md` still apply.

## What the operator wants

A seller can put a product live and say what they need from creators, like a job on Upwork
or a gig on Fiverr. Creators sell it with their own code and product link (affiliate), and
the seller sees who sold what.

## What already exists (reuse; do not rebuild)

- Listing and terms model:
  - `MarketListing`: `product_id` is required (FK to `products`), images, `deal_mode`
    OPEN/APPROVAL, `destination` (String(16): FORM, MESSENGER, WHATSAPP), `auto_approve`
    JSON, `max_creators`, `ends_at`, moderation, publish.
  - Versioned terms (`market/terms.py` TermsV1): PERCENT or FIXED, cap, new-customer bonus,
    `customer_discount_bps` up to 3000, attribution window, hold override, samples, tiers,
    `min_level`.
  - A lower deal waits `market_terms_notice_days` (default 7); a better one applies at once.
  - Hold default `market_hold_default_days` = 10.
- Contracts and attribution:
  - Contracts carry tracking links (several per contract), a promo code (changeable once),
    posts (proof), sample requests, invites and applications.
  - Attribution by code, link, Messenger ref or seller tag.
  - `/orders?via_creator=true`; `POST /market/listings/from-product`;
    `POST /market/listings/{id}/images`.
- Screens:
  - Wizard `(seller)/creators/deals/new` (4 steps; step 1 picks only from `/products`).
  - Creator deal page `(studio)/studio/deals/[slug]`; Opportunities.
- Product create (`POST /products`) needs only `name`.
- V6 campaigns (paid content) are built and globally off.

## The gaps (root causes)

- G1 A network-only seller cannot list. Step 1 only lists `/products`; they have no
  products, and a listing needs a `product_id`.
- G2 The seller has no page for one listing. There is no `/creators/deals/[id]`, so they
  never see each creator's code, link, clicks, orders, delivered or earned.
- G3 Buyers can only order on the order page, Messenger or WhatsApp; there is no "your
  website or Facebook post".
- G4 The wizard does not show the brief (key points, do, don't, hashtags) or creator
  requirements (niche, platforms, followers). The terms extras (buyer discount, samples,
  tiers) are not explained in taka.
- G5 Nothing asks "what do you need?": sell through creators vs get content made.

## Decisions (final)

- **L1 One entry, "Post a listing".** It sits in the Deals header, on Home and in ⌘K.
  - Step 1, "What do you need?": "Sell my product through creators" (Live) or "Get content
    made" (Early access).
  - Get content made shows the early-access note from `network_features.campaigns`; it
    never errors. When campaigns are OPEN it goes to the existing campaign brief.
- **L2 Product step.** Pick a shop product, or "Add a new product" inline: name, price,
  category, up to 6 photos, short description EN/BN.
  - It makes a normal product, with stock tracking off unless the seller turns it on, so
    the Workstation sees it later.
  - Product and listing are saved in one transaction (B1).
- **L3 Commission step, in taka.** Percent or fixed; buyer discount with the creator's code
  (0–30 %, steps of 5); free samples toggle.
  - "More options" stays folded: new-customer bonus, tiers, cap.
  - The right-hand card "What creators see" (earn ~৳X per delivered order) and the line
    "Your cost, clearly" update live.
- **L4 Creators step.** "Anyone who matches, instantly" (OPEN) or "I approve each creator"
  (APPROVAL, with a short pitch).
  - Requirements: niches, platforms, min followers, min level, max creators, end date.
  - Checked by the server on take and apply (B3). Creators see "You qualify ✓ / ✗".
- **L5 Where buyers order.** Four choices:
  - ecomsbd order page (recommended, tracked by itself);
  - Messenger;
  - WhatsApp;
  - "Your website or Facebook post": new destination WEBSITE with a URL. The creator's
    tracked link goes there through `/go`; buyers use the code; the seller adds the order
    with it.
- **L6 Brief step.** Three key points, do, don't, hashtags (EN/BN).
- **L7 Check and publish.** Summary rows with Edit. Publishing needs VERIFIED (R3);
  otherwise the listing saves as a draft and the verification card shows.
- **L8 Seller listing page `/creators/deals/[id]`** (`ListingSeller.dc.html`).
  - Header: status, terms in one line, Copy deal page link, Edit, Pause.
  - KPIs: clicks (30 days), orders, delivered, clicks that became orders, commission earned.
  - Tab Creators: code, Copy link, clicks, orders, delivered, earned, status, and "Add an
    order with a creator code".
  - Tab Requests: pitch, Approve, Decline.
  - Tab Performance: orders and delivered by week; best posting time from real order times.
  - Tab Deal terms: version history and the notice rule.
  - Right side: Invite more creators (recommended, with reasons) and the deal page link.
  - "Your deals" cards open this page.
- **L9 Creator deal page** (rework `/studio/deals/[slug]`, `DealCreator.dc.html`).
  - Left: gallery, shop trust line (verified, pays on time, rating), brief, creators on it.
  - Right card: "You earn ~৳X per delivered order" with the terms in plain words (rate of
    the discounted price, delivered only, hold days from settings).
  - Calculator: per week → per month, labelled as an estimate.
  - "You qualify" list. Actions: Take this deal (OPEN) or Apply with a short pitch
    (APPROVAL); Ask for a free sample.
  - After joining: link (copy), code (change once), Copy caption and link, Add your post.
- **L10 Opportunities cards.** Each shows "You earn ~৳X", the buyer discount, shop trust and
  "N creators on it". Filters: niche, earning, discount, new shops.
- **L11 Edits after publishing stay versioned** (existing classify). The edit screen says a
  better deal applies now and a lower one after the notice period.
- **L12 Everywhere:** EN + BN, works at 360 px, real numbers only. Every estimate is labelled.

## Allowed backend changes (only these)

- **B1** `POST /market/listings/with-product`: makes the product (and photos) and the
  listing in one transaction; same permissions as from-product.
- **B2** One additive migration, the next free id after `a70001`. Nullable
  `market_listings.destination_url` and `market_listings.brief` JSON (points[], do, dont,
  hashtags). Add WEBSITE to `Destination`: the column is String(16), so no type change;
  widen a check constraint only if one exists. Require `destination_url` (https only) when
  the destination is WEBSITE.
- **B3** Requirements in `auto_approve`: {niches[], platforms[], min_followers,
  min_level}. Validate on save; `{}` keeps meaning "no requirement".
  - OPEN: take only when the creator matches.
  - APPROVAL: show the seller match / no match.
- **B4** `GET /market/listings/{id}/creators` (per contract: creator card, code, links,
  clicks, orders, delivered, earned, status), only if contracts + attribution cannot give
  it in one call.
- **B5** `GET /market/listings/{id}/performance?weeks=4` (weekly orders and delivered,
  order-time histogram), only if it cannot be done cheaply on the client.
- **B6** `/go` and the public deal page handle WEBSITE: log the click, then redirect. The
  deal page shows "Order on the shop's page" plus the code.

Anything else missing goes in the ledger; do not build it.

## Phases (one run; do not stop between phases)

- **L-1 Backend:** B1–B6 with tests; migration up and down on a local DB. Before merging
  this PR, pause Northflank auto deploy on the API and the worker (approved).
- **L-2 Seller web:**
  - The 7-step wizard replaces `deals/new`. Keep the path; autosave the draft.
  - The listing page `/creators/deals/[id]`. Static routes win over the `shell-routes.mjs`
    rewrites (afterFiles), so `/creators/deals/new` must still render: test it.
  - The entries on Home and in ⌘K.
- **L-3 Creator web:** deal page rework; Opportunities cards and filters.
- **L-4 Phone (Flutter):**
  - Seller: "Post a listing" (same 7 steps, one per screen); the listing page (Creators tab
    with copy).
  - Creator: the deal page with Take / Apply, link and code.
  - EN + BN at 360, no overflow.
- **L-5 Finish:**
  - Full suites once.
  - Release with the release doc: migration first (expand), then API and worker, then web;
    smoke; 10-minute watch; resume auto deploy.
  - The pre-approved rollback rule applies.

Credit rules: read narrowly; start from the gaps above; targeted tests per phase;
screenshots only of the changed screens (360 and 1440, EN and BN, signed in with the saved
test seller and creator). After each phase, update the ledger and go on to the next. If
your context is compacted, re-read the ledger and continue from the Now line.

Stop and ask ONLY if:
- the saved test sign-ins are missing;
- a change needs a decision not written here;
- a release rollback happened.

## Prompt (paste once)

```text
Read docs/build/LISTINGS_PROMPT.md fully, then sections 0, 2, 3 and 4 of
docs/build/NETWORK_GLASS_PROMPT.md. Add a "Listings" table L-1…L-5 to
docs/build/PROGRESS_NETWORK_GLASS.md. Then do L-1 to L-5 in order in this one run without
stopping between phases, merging each phase PR when CI is green, as the file says. Stop only
for the three reasons the file lists. At the end report in 10 lines: each decision L1–L12
done or not and where it shows, the release versions, and anything I must do.
```
