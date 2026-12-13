# ecomsbd network-first design — screen spec (2026-12-13)

Approved by the operator on 2026-12-13. Source canvas: "ecomsbd network-first UX design"
(claude.ai). The `.dc.html` files next to this spec are the canvas's artboards: read them
for exact copy, colours, spacing and layout (they use a canvas runtime, so read them as
source, do not try to open them in a browser). Sample names and numbers in them are made
up; real screens show real data.

Data sources below are the existing API first. Verify each one before use; add a new
endpoint only where NETWORK_GLASS_PROMPT.md section 6 allows it.

## Look (all screens)

- Font: Reddit Sans + Noto Sans Bengali (already self-hosted for the site).
- Network: white sidebar, `#f5f7fa` page, white cards (16 px radius, 1 px `#e3e8ee`),
  brand `#ff4500` with ink text `#0b1220`/`#11161d`, links `#b53100`.
- Studio: same structure, purple `#6d4aff` (white text), soft `#f7f5ff` page, borders
  `#e6e0ff`, links `#4a2fc4`.
- Workstation: today's navy frame, unchanged, plus "← Network".
- Status chips: Live (green `#0f7a45` on `#e7f4ec`), Early access / Soon (blue `#1d4fb8` on
  `#ebf1fd`), New (grey).
- Buttons are pills, min 44 px tall. Glass (P3/P6) is applied on top of this, not instead.

## Main.dc.html — product map (reference only)

Who lands where (seller → Seller Dashboard, creator → Creator Studio), the Workstation as
an optional app, the public pages, and the six-step money loop: post a deal → invite
creators → creator shares link or code → order comes in (Deals › Orders) → shipped,
delivered → creator paid (weekly statement in Payments).

## SellerHome.dc.html — Seller Home `/home`

Order of blocks (top to bottom):
1. Date line, "Good afternoon, {shop}", one-line summary ("Your creators brought N orders
   since yesterday. M are waiting for you to ship."). Actions: Post a deal, Invite
   creators (primary).
2. "Today in your Workstation" strip (navy): orders, to ship, COD due, Open Workstation.
   Only when `workstation_used`. Data: `/analytics/home`.
3. Two columns:
   - "How creators are doing for you": 7 / 30 days switch; 4 tiles (orders from creators,
     delivered, delivery rate, commission to pay) with change vs the previous period;
     bars per day (7 d) or per week (30 d); "best creator" line with "Say thanks"
     (opens Messages with that creator). Data: `GET /market/seller/overview?days=` (new,
     P4) or the existing calls it would replace.
   - "Needs you today": one row per open job with its action (orders to ship → Deals ›
     Orders; creators asking to join → Deals › Requests; statement due → Payments; unread
     creator message → Messages). Count chip "N left". When none: "All caught up". Data:
     `/orders?via_creator=true&status=…`, `/market/applications`, `/market/money/summary`,
     the deal inbox unread count.
4. Featured: "Creators picked for {shop}", one large channel-style card at a time with
   dots and prev/next: avatar, name, verified, handle · niche · city, bio, 3 video tiles,
   6 stats (followers, median views, delivered orders, delivery rate, rating, open deal
   slots), "Why we picked {name}" (3 reasons), Invite to {deal} (→ "Invited ✓"), View
   full profile, save. "Paid packages from ৳X · opening soon" while hires are off. Data:
   `/discovery/creators/recommended` (+ `reasons`), `/network/founding`,
   `/network/creators/{handle}`.
5. Two columns:
   - "Creators matched to your deals": a tab per live deal; 4 compact cards each with 2
     reason chips, Invite (→ "Invited ✓") and save. Data: `/market/listings`,
     `/discovery/creators/recommended?listing=`, `/market/invites`, `/shortlists`.
   - "Your creator team" (top 4 by commission, last 30 days: rank, orders, delivered,
     earned; "All N"). "Bring the creators you know": "2 of 5 joined", progress bar,
     copy invite link (→ "Link copied ✓"), WhatsApp, Messenger. Data: `/market/contracts`,
     commissions, `/network/invite-link`.
6. Two columns:
   - "On your deals right now": newest 5 events (order with a creator's code, link clicks
     today, applications, delivered with commission counted, follows). Data: the shop's
     existing notifications (market and hire kinds); no new event store.
   - "Shop profile N%" meter with the missing items as links (P5 fields), and the "Paid
     hires and campaigns" early-access card.

## SellerCreators.dc.html — Creators `/creators/explore`

- Header "Creators" + "Invite by link". Tabs: Search · Recommended for your deals ·
  Shortlists (count).
- Search: one big search box ("Name, handle or style"), chips for niche (All, Fashion,
  Beauty, Home, Food, Kids, Gadgets), platform (Facebook, YouTube, TikTok, Instagram) and
  Verified channel / Open for work. Advanced filters stay a plan entitlement.
- Results: "N creators", sort; grid of channel cards (cover band, avatar, badge Verified /
  Rising / Founding, name, handle · niche, followers + platform, median views, delivered;
  Invite to deal; save).
- Empty (launch day; tweak "Empty" on the artboard): "Creators are joining now" + copy
  invite link + WhatsApp; "Clear filters" only when a filter is set.
- Founding creators band at the bottom.
- Data: `/creators/explore`, `/creators/spotlight`, `/discovery/creators/recommended`,
  `/shortlists`, `/market/categories`.

## SellerDeals.dc.html — Deals `/creators/deals`, tab "Orders from creators"

- Header "Deals" + "Add an order with a creator code" + "Post a deal". Tabs: Your deals ·
  Requests · Creators · Orders from creators (count to ship).
- "How an order counts: 1 Confirm → 2 Ship → 3 Delivered: commission counts".
- Filter chips: To confirm, To ship, On the way, Delivered, Returned (counts).
- Table (plain `<table>`, no kit inside rows): order # and time, customer and area,
  creator and deal (with code / deal page / Messenger), amount (COD) and commission
  (estimate until delivered), status chip, one action (Ship, Mark delivered, Counted,
  Why?).
- Ship drawer: "Book a courier" (connected courier, tracked, counts by itself) or "Ship it
  myself" (record now, mark delivered later); primary "Book {courier} pickup"; a quiet line
  "Want every order, stock and COD money in one place? Open the Workstation".
- Data: `/orders?via_creator=true`, order create with `creator_code`, courier booking,
  `/consignments` (manual send and outcome), `/market/orders/{id}/attribution`,
  `/market/commissions`.

## SellerCampaigns.dc.html — early-access pattern (Campaigns, Hires, paid briefs)

- Title + "Early access" chip; one-line promise.
- Status card: "Opening in stages" + chips (shop approved, Campaigns early access, Paid
  hires early access); "Tell me when it opens" (→ "You are on the list …"; existing
  `POST /early-access`); "Meanwhile, post a commission deal".
- "How campaigns will work": 3 steps. "Work you can ask for": 5 chips. The DIRECT-payment
  line about payment protection coming with the bank partner.
- Shown whenever `network_features.campaigns` (or `direct_hire`) is EARLY_ACCESS.

## AppSwitch.dc.html — Network ↔ Workstation

- Network top bar: Workstation button (grid icon) opens "Your apps": ecomsbd Network (you
  are here) and Workstation (Open →); note: never-used shops see "Set up Workstation ·
  free" and nothing from it on Home.
- Workstation: today's navy sidebar, brand "ecomsbd Workstation", "← Network" first in the
  top bar. Same screens and URLs.

## SellerPhone.dc.html — seller Home on the phone (Bangla)

Header (shop, Workstation icon, notifications); greeting and promise; two buttons
(ক্রিয়েটর ইনভাইট, ডিল পোস্ট করুন); "আজ আপনার কাজ" (3 rows with actions); navy
Workstation strip (only when used); invite card. Bottom tabs: হোম · ক্রিয়েটর · ডিল ·
মেসেজ · আরও.

## StudioPhone.dc.html — creator Home on the phone

Header; "Hi, {name}" + promise; earnings (on hold, due this week, paid so far); "Deals for
you" (Live) with 2 deal rows and "See all deals"; paid briefs early-access note. Bottom
tabs: Home · Opportunities · My work · Earnings · Profile.

## StudioHome.dc.html — Creator Studio Home `/studio`

1. Date, "Good afternoon, {name}", summary ("৳X is coming to you on Thursday. Your links
   got N clicks this week."). Code chip + "Copy my link".
2. Two columns:
   - "Money on its way to you": 4 steps with amounts: 1 Orders on the way (TRACKED/PENDING),
     2 On hold (EARNED; "safe from returns in N days"), 3 Due {day} (RELEASABLE/STATEMENTED,
     highlighted), 4 Paid to you (SETTLED). Line on DIRECT payments to bKash or bank.
     Data: `/market/earnings/summary`, `/market/commissions`.
   - "Level N": progress to the next level and what is left; profile % with the missing
     steps. Data: `/market/trust`, the creator profile.
3. "Share kit": a tab per active deal; link + code; ready caption (Bangla template per deal
   with product, shop, code; English when the UI is English); "Copy caption and link"
   (→ "… copied ✓"), Facebook, WhatsApp, TikTok caption; 4 stats for that deal (clicks
   today, orders, delivered, earned this week). Data: `/market/contracts` (has clicks),
   `/market/attributions`.
4. "Deals picked for you" (Live): filters For you · Highest earning · New shops; cards with
   product tile, "N creators on it", title, shop, "You earn ~৳X" in taka + terms, 2 reason
   chips, "Take this deal" (→ "Taken ✓ Your link is ready") or "Apply". Data:
   `/discovery/feed`.
5. Two columns: "Shops looking for creators like you" (3 brands, pays-on-time badge,
   Follow → "Following ✓"; `/network/brands`); "Fashion this month" leaderboard (top 5,
   then the creator's own row, "N more delivered orders puts you in the top 5"; only if
   the creator opted in and boards are on; `/creators/leaderboards`).
6. Two columns: "On your deals right now" (orders with your code, statement paid, invites,
   a return told plainly) from notifications; paid briefs early-access card with "Make my
   rate card".
