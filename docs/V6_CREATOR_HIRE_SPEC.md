# ecomsbd V6 — Creator Hire & Sponsored Content Master Build Spec

> **Where this file lives:** `docs/V6_CREATOR_HIRE_SPEC.md`. **Progress:** `docs/build/PROGRESS_V6.md`
> (template in §9). **Run prompts:** §11. Read §1 every session, then only the WP you are on.
> **Builds on V5** (`docs/V5_CREATOR_MARKETPLACE_SPEC.md`). Every V5 invariant, locked decision
> and budget still holds unless this file says otherwise.
> **Start only after the V5 go-live gate (G-M7).** V6 must not delay the V5 release.

Written 2026-12-07 against V5 (branches v5/m0–m7, migration head `a57001`).

---

## 0. What V6 adds

### 0.1 The product in one paragraph

V5 lets creators earn **commission on delivered orders**. V6 adds **paid creator work**:
a seller can pay a creator for a product segment inside a video, an overlay banner on a
video, a Reel/Short, a live session, a story set or a ready-to-use ad video (UGC), priced
**flat, per 1,000 verified views (CPM), per verified click (CPC), on delivered orders (CPA)
or a mix**. Sellers post a **campaign brief**; creators **apply or bid**; the seller compares
bids with predicted views and price fairness, then **hires**. Sellers can also open any
creator's **channel-style profile** (like a YouTube/Facebook channel page: verified stats,
portfolio, rate card, reviews) and **hire directly**. ecomsbd verifies that the content went
live, measures views from the platform's own API, settles money through escrow, and handles
revisions, deadlines and disputes.

Promise for copy: **"Brief dao, creator bid korbe, verified view ar sale dekhe taka — sob ek
jaygay."**

### 0.2 The four ways to work together

| Way | Who starts | Best for | Phase |
|---|---|---|---|
| **Commission deal** (V5) | seller lists, creator takes | sales-only, no upfront cost | V5 |
| **Campaign + bids** | seller posts brief → creators apply/bid → seller hires | sponsored videos, overlays, launches | H2 |
| **Direct hire** | seller opens a creator profile → rate-card package or custom offer | sellers who already know the creator | H2 |
| **Swarm campaign** | seller sets one price and N slots → many micro-creators join | festival pushes (Eid, Puja, 11.11), new launches | H4 |

### 0.3 Verified platform facts this design depends on (checked 2026-12-07)

| Platform | What we can verify | Needs |
|---|---|---|
| YouTube (long videos, Shorts) | public view/like/comment counts of any public video through YouTube Data API v3 `videos.list` (1 quota unit per call, up to 50 ids per call); default quota 10,000 units/day | only an API key — **no creator login**; works from day one |
| Facebook **Page** videos/Reels | `total_video_views` (3-second-or-complete views) via `/{video-id}/video_insights` | creator connects the Page; Page access token with ANALYZE task; Meta App Review (`pages_read_engagement`, `read_insights`) |
| Facebook **personal profile / group** videos | **not available** via API | → only FLAT, CPC or CPA pricing, never CPM |
| Instagram Feed/Reels/Stories | `views` media insight (replaced plays/impressions in 2025) | professional account connected; `instagram_business_manage_insights` (or `instagram_manage_insights`); App Review |
| TikTok | `view_count` per video via Display API `/v2/video/query/` | creator authorises via Login Kit; app approval for Login Kit + Display API; scopes `user.info.basic`, `video.list` |
| Any platform | clicks and delivered orders | ecomsbd's own `/go` links, codes and courier truth (V5) |

Consequence (locked, H3): **CPM is allowed only where views come from an API.** At launch
that is YouTube; Facebook Pages, Instagram and TikTok switch on when their app reviews pass.
Everything else is FLAT, CPC, CPA or hybrids of those.

### 0.4 Scope

**In V6:** campaigns and briefs; applications, sealed bids, counter-offers; direct hire from
rate cards; swarm campaigns; placement formats (§2.2); pricing models (§2.3); deliverable
workflow (brief → draft → revisions → approval → publish → measure → settle); social account
connections and verified metrics; view-fraud rules; escrow milestones; UGC usage licences;
channel-style creator profiles and the seller **Explore** page; media kits; Overlay Studio;
AI brief/script/pitch helpers; price, view and budget intelligence; campaign dashboards;
disputes for deliverables.

**Not in V6:** hosting or editing video files, ad buying on the seller's behalf, automatic
reposting to platforms, music licensing, creators outside Bangladesh.

---

## 1. Global rules

### 1.1 Inheritance

V5 §1 applies in full (precedence, invariants, locked decisions M1–M16, conventions, DoD,
session rules, free-tier budgets). V6 adds the rules below.

### 1.2 V6 invariants

1. **Views are money only when an API reported them.** Screenshots, creator statements or
   estimates never settle a CPM amount. Self-reported numbers are labelled "creator-reported".
2. **An unverified platform capability is unsupported** (V4 invariant) — each platform adapter
   has a YAML capability manifest; CPM is offered only for (platform, account type) pairs whose
   manifest declares `verified_views: true` and whose connection is live.
3. **Money before work.** A hire with FLAT or CPM money is funded (ESCROW) before the creator
   is asked to start. In DIRECT mode the hire is labelled **Unprotected** (§2.7).
4. **Snapshots are append-only.** Every metric reading is a new row with source, time and raw
   value; settlement reads snapshots, never live API calls.
5. **One settlement function.** `hires.settlement.settle(terms, snapshots, clicks, orders)` is
   pure; amounts are never typed by hand. Corrections are new adjustment rows.
6. **Disclosure is required.** Every sponsored deliverable carries the platform's paid-partnership
   / paid-promotion disclosure; the creator confirms it at publish and the seller can reject on
   its absence.
7. **Creator data on profiles is creator-controlled.** Only fields the creator publishes are
   public; audience demographics only as aggregates; tokens are encrypted and never leave the API.
8. **ML ranks and predicts; rules decide money** (V5 M8). Predicted views never change an amount.

### 1.3 Locked decisions

| # | Decision |
|---|---|
| H1 | A paid job is a **Hire** (PartyOwned, one seller + one creator). A **Campaign** is the seller's brief that produces many hires. Direct hire = a hire without a campaign. V5 commission contracts stay separate; a hire may *also* create a V5 contract for its CPA part. |
| H2 | Bids are **sealed**: a creator sees only their own bid; the seller sees all. No public price wars. |
| H3 | **CPM only with API-verified views** (§0.3). FB profile/group, WhatsApp and screenshots → FLAT/CPC/CPA. |
| H4 | Views are counted at a **settle day** chosen in the brief (7, 14 or 30 days after publish, default 7), capped by budget; 20% of a CPM amount is **held back** until a **+30-day recheck**; if views fell > 10% (platform removed invalid views) the held amount is reduced pro rata. |
| H5 | **ESCROW required** for protected FLAT/CPM hires. Until the payment partner is live, hires run as **DIRECT-Unprotected** with milestone confirmations, capped at `HIRE_DIRECT_MAX_PAISA` per hire, both sides opting in. |
| H6 | Deliverables are **links, not files**: drafts are unlisted/private links (YouTube unlisted, Drive, FB draft preview) or ≤ 20 MB images; ecomsbd does not host video. |
| H7 | Max **2 revision rounds** per deliverable unless the hire says more; seller review window 72 h, then **auto-approve**. |
| H8 | Platform adapters are **ports with manifests** (`SocialPlatform`); YouTube public stats ship first; Meta and TikTok adapters ship as fakes + `BLOCKED` until app approval. |
| H9 | Creator profile page lives on the public network at **`ecomsbd.com/@handle`** (V5 storefront grows into the channel page); the seller Explore page lives in the workspace at **`app.ecomsbd.com/creators/explore`**. |
| H10 | Fees (config): seller service fee on hire value FREE 10% · STARTER 8% · PRO 5%; creator fee 5% on hire payouts (0% stays on V5 commission). |
| H11 | Matching, price advice and bid ranking reuse the **V5 discovery ports** (new surfaces, same Ranker/Embedding/VectorIndex). |
| H12 | Swarm campaigns use **fixed price per slot**, never auctions. |

### 1.4 Budgets added by V6

| Resource | Limit | V6 budget |
|---|---|---|
| YouTube Data API | 10,000 units/day default; `videos.list` = 1 unit for up to 50 ids | ≤ 3,000 units/day (snapshots batched 50 ids per call ⇒ ≤ 150,000 video readings/day); profile portfolio sync ≤ 2,000 units/day; alert at 70% |
| Meta / TikTok APIs | per-app rate limits | adapter-level token bucket; backoff on 4xx/429; never retry storms |
| Database | V5 §1.7 + retention | snapshots: dense for 30 days, then one per week until settle+90 days, then deleted except the settle-day and recheck rows |
| Storage (R2) | free tier | overlays, thumbnails, evidence images only (≤ 20 MB each); no video files |

---

## 2. Product rules

### 2.1 Roles

Seller permissions extend V5: `hire.manage` (campaigns, bids, hires, approvals), `hire.money`
(fund, release, refunds). Creator roles as V5; an agency MANAGER can bid and deliver for each
creator tenant it manages.

### 2.2 Placement formats (catalogue, data-driven in `hires/formats.yaml`)

| Code | What the creator delivers | Typical platforms | Pricing allowed | Proof checked |
|---|---|---|---|---|
| `MIDROLL_SEGMENT` | 20–90 s product segment inside a longer video (position: first third / middle / end) | YouTube, FB Page | FLAT, CPM, FLAT+CPM, hybrid with CPA | live link, segment timestamps, disclosure, seller confirm |
| `DEDICATED_VIDEO` | whole video about the product (review, tutorial, unboxing) | YouTube, FB Page, TikTok | FLAT, CPM, FLAT+CPM | live link, disclosure |
| `SHORT_VIDEO` | Reel / Short / TikTok 15–90 s | IG, FB, YouTube Shorts, TikTok | FLAT, CPM, FLAT+CPM | live link |
| `OVERLAY_LOWER_THIRD` | burned-in bar at the bottom (product photo, price, code/QR) for ≥ N seconds | any video | FLAT, CPM (lower rate) | timestamps + seller confirm |
| `OVERLAY_CORNER` | small corner badge/logo for ≥ N seconds or whole video | any video | FLAT, CPM | timestamps + seller confirm |
| `OVERLAY_TOP_BANNER` | top banner strip (sale message) for ≥ N seconds | any video | FLAT, CPM | timestamps + seller confirm |
| `END_CARD` | 5–10 s product slate at the end | any video | FLAT | timestamp |
| `PINNED_LINK` | pinned comment / description link + code | YouTube, FB, IG | CPC, CPA | link present, clicks via `/go` |
| `STORY_SET` | 3–5 story frames with link sticker | FB, IG | FLAT, CPC | screenshots + link clicks (IG views when connected) |
| `LIVE_SHOUTOUT` | product mention in a live stream (min minutes on screen) | FB Live, YouTube Live, TikTok Live | FLAT, hybrid with CPA | live link/VOD, timestamps |
| `LIVE_SELLING` | full selling session for the seller's products with codes | FB Live | FLAT per session + CPA | VOD link, code orders |
| `UGC_ASSET` | video/photo files for the **seller's own** Page and ads; no posting by creator | — | FLAT × licence multiplier | file link delivered + approved |
| `GIVEAWAY` | contest run by the creator, prizes from the seller | FB, IG, YouTube | FLAT (+ prizes as seeding orders) | post link, winners list |
| `BUNDLE` | several of the above as one hire | mixed | per item | per item |

Every format declares in YAML: allowed platforms, allowed pricing models, required proofs,
default SLA days, min on-screen seconds (overlays), whether CPM is permitted per platform.

### 2.3 Pricing models and settlement

All amounts integer paisa. `settle()` (pure) returns `{gross, fee_seller, fee_creator,
holdback, payable_now, explain[]}`.

| Model | Terms | Settled amount |
|---|---|---|
| `FLAT` | `price_paisa`, `min_live_days` (default 30) | `price` at the settle day if the content is still live; 20% held to the +30-day **live recheck** (removed before `min_live_days` → holdback refunded to the seller). `UGC_ASSET`: full price on file approval |
| `CPM` | `rate_per_1000_paisa`, `cap_paisa`, optional `min_guarantee_views` | `min(cap, floor(rate × V_settle / 1000))`; 20% held to the +30-day recheck |
| `FLAT_PLUS_CPM` | `base_paisa` + CPM above `threshold_views` | `base + min(cap − base, floor(rate × max(0, V − threshold)/1000))` |
| `CPC` | `rate_per_click_paisa`, `cap_paisa` | `min(cap, rate × verified_clicks)`; clicks from V5 `/go` minus bots |
| `CPA` | V5 terms | V5 commission engine (a V5 contract is created for the hire) |
| `HYBRID` | any one of the above + CPA | sum of parts |

`V_settle` = views from the newest snapshot at or before `published_at + settle_days`, from an
API source only. If the snapshot job missed the settle day, use the first snapshot after it
(never interpolate). **Recheck at +30 days:** if `V_recheck < 0.9 × V_settle`, the holdback is
reduced to `holdback × V_recheck / V_settle`; otherwise it is released. A min-guarantee that is
missed pays pro rata `rate × V/1000` (never below zero, never above cap).

Worked example (Appendix A.1): ৳150 per 1,000 views, cap ৳8,000, 42,300 views at day 7 →
gross **৳6,345**, ৳5,076 released now, ৳1,269 held; at day 30 views are 40,100 (−5.2%) →
holdback released in full.

### 2.4 Verification ladder

| Level | Source | Badge | Can settle CPM? |
|---|---|---|---|
| L0 | creator-reported (screenshot) | "Creator-reported" | no |
| L1 | public API without creator login (YouTube) | "Verified views ✓" | yes |
| L2 | creator-connected API (FB Page, IG professional, TikTok) | "Verified views ✓" | yes |
| L3 | ecomsbd-tracked (clicks, orders, delivered) | "Tracked by ecomsbd ✓" | CPC/CPA |

**Snapshot schedule** per published deliverable: +1 h (live check), +1 d, +3 d, +7 d, the settle
day, +30 d recheck; plus daily during the settle window. **Live check** fails (removed, private,
wrong video) → creator gets 24 h to fix, then the hire goes to dispute automatically.

**View-integrity rules** (deterministic, reason codes, V5 §3.10 style):
- `VIEW_SPIKE`: views gained in any 24 h window > 5 × the creator's median day-1 views for that
  platform (from portfolio history) and engagement ratio below the creator's P10 → extend
  holdback to 50% and send to review.
- `ENGAGEMENT_ANOMALY`: (likes + comments)/views z-score < −3 against the creator's own last 20
  videos → review flag.
- `REGION_MISMATCH` (when an audience breakdown exists): Bangladesh share < 30% when the brief
  asked for BD → review flag.
- `RECHECK_DROP`: H4 rule (automatic, pro rata).
Flags never change amounts by themselves except `RECHECK_DROP` (formula) and the holdback
extension (bounded). Support decides reviews.

### 2.5 Campaign and hire lifecycle

**Campaign:** `DRAFT → OPEN` (accepting applications/bids until `apply_until`) `→ REVIEWING →
RUNNING` (≥ 1 hire active) `→ CLOSED`; or `CANCELLED` (only while no hire is funded).

Campaign brief fields: title, product(s) (from V5 listings or products), objective
(`AWARENESS` views / `TRAFFIC` clicks / `SALES` orders), formats wanted, platforms, pricing
model(s) allowed, total budget and per-creator max, creator requirements (niches, districts,
min verified followers/median views, level, language, gender if relevant), key messages,
do/don't list, disclosure reminder, references, timeline (apply-until, draft-due, publish
window), settle day, samples offered (V5 seeding), visibility (`PUBLIC` in Opportunities feed /
`INVITE_ONLY`).

**Applications vs bids.** If the brief fixes the price (e.g. ৳3,000 FLAT per Short), creators
**apply** (pitch + sample links). If the brief allows bidding, creators **bid**: per format —
pricing model, price/rate/cap, delivery date, revisions, pitch, sample links. A creator may
edit a bid once and withdraw any time before it is accepted. Open bids per creator are capped
by level (L1 5 · L2 10 · L3 20 · L4 40) to stop spam. Seller can **shortlist**, **counter**
(new terms → creator accepts/declines) or **decline** (optional reason).

**Hire states:**

```
OFFERED ─accept→ ACCEPTED ─fund→ FUNDED (ESCROW) | CONFIRMED (DIRECT)
   → IN_PROGRESS → DRAFT_SUBMITTED ⇄ REVISION_REQUESTED (≤ 2)
   → DRAFT_APPROVED → PUBLISHED (live check ok) → MEASURING (until settle day)
   → SETTLED (→ holdback RELEASED or REDUCED at +30 d)
Side exits: DECLINED · EXPIRED · CANCELLED (rules §2.6) · DISPUTED (freezes money) · RESOLVED
```

SLA timers (config): creator accepts an offer within 48 h; draft by `draft_due`; seller reviews
within 72 h (else auto-approve); creator publishes within 7 days of approval and inside the
brief's publish window; late by > 3 days → seller may cancel with full refund.

`UGC_ASSET` ends at `DRAFT_APPROVED` + file delivery (no publish/measure). `LIVE_*` publishes
the VOD link after the live.

### 2.6 Cancellation and refunds (ESCROW; DIRECT mirrors with confirmations)

| When | Who cancels | Money |
|---|---|---|
| before ACCEPTED | seller | nothing funded |
| after FUNDED, before draft | seller | 100% refund minus 0 fee |
| after FUNDED, before draft | creator | 100% refund; creator reliability −1 |
| draft submitted, seller rejects after 2 revisions | either | **kill fee** 30% of FLAT part to creator, rest refunded (dispute possible) |
| creator misses publish deadline > 3 days | seller | 100% refund |
| published, then removed by creator before settle day | auto → dispute | default outcome: FLAT 0, CPM on views until removal |

### 2.7 Money

- **ESCROW:** seller funds `price` (FLAT) or `cap` (CPM/CPC) + seller fee at FUNDED; ledger
  entries `HIRE_FUND`, `HIRE_RELEASE`, `HIRE_HOLDBACK`, `HIRE_REFUND`, `HIRE_KILL_FEE`
  (V5 market ledger, new entry kinds, balanced, business keys). Unused cap is refunded at
  settlement. Payout to the creator through the V5 payment rail.
- **DIRECT-Unprotected (until the partner is live):** two milestones — *advance* (≤ 50%,
  seller pays creator directly after ACCEPTED, creator confirms receipt) and *final* (after
  settlement, same confirmations). Both parties see an "Unprotected — ecomsbd cannot recover
  money" banner and must opt in; capped at `HIRE_DIRECT_MAX_PAISA` (default ৳10,000). Seller
  fee is invoiced monthly as in V5 DIRECT. Unpaid milestones → V5 overdue rules.
- **Fees** (H10) shown before confirming; creator sees net.

### 2.8 UGC licences

`ORGANIC_90D` (×1.0), `PAID_ADS_90D` (×1.5), `PAID_ADS_1Y` (×2.0), `PERPETUAL` (×3.0) applied
to the UGC base price; licence text versioned (EN/BN, legal review), stored on the hire;
creator may not resell the same asset to a competitor during the licence.

### 2.9 Disclosure

At publish the creator ticks "Paid partnership / paid promotion label is on" and pastes the
link; the seller can reject a deliverable without it. Copy explains in Bangla how to turn on the
label per platform (texts reviewed by the operator; link to each platform's help page).

### 2.10 Cross-cutting rules (do not skip)

1. **Chat:** every bid, invite and hire uses the V5 deal threads (`market_threads` gets a
   nullable `hire_id` / `campaign_id`); V5 anti-bypass masking applies until a hire is
   ACCEPTED.
2. **Tracking:** every hire gets its own V5 tracking link and promo code
   (`market_tracking_links` / `market_promo_codes` get a nullable `hire_id`), so clicks (CPC),
   orders (CPA) and results show for every hire, whatever its pricing model. Overlays and
   pinned links use that link's QR/code.
3. **Creator capacity:** creators set `max_active_hires` and availability (`OPEN`, `BUSY`
   until a date, `CLOSED`); offers and invites beyond capacity are refused with a clear message.
4. **Age:** a creator must attest 18+ before receiving any paid hire (stored as an attestation
   timestamp, never a date of birth). Without it: commission deals only.
5. **Brief moderation:** campaigns pass V5 listing moderation (prohibited categories, claims);
   flagged briefs go to `PENDING_REVIEW`.
6. **Live check without an API** (FB profile, WhatsApp, story screenshots): the seller
   confirms the content is live within 72 h, else it is auto-confirmed; the creator uploads
   up to 3 screenshots as evidence. These hires can never be CPM (H3).
7. **Funding:** CPM/CPC hires fund the cap + seller fee on the cap; unused cap and its fee are
   refunded at settlement. Swarm campaigns fund `slots × price` + fee when published; unfilled
   slots are refunded at `apply_until`.
8. **DIRECT-Unprotected eligibility:** seller ≥ 30 days on ecomsbd and no V5 overdue
   statement; creator level ≥ 2. Otherwise ESCROW only.
9. **Reviews:** both sides may review after SETTLED (or after a resolved dispute), double-blind
   (V5 §3.12); hire reviews feed on-time/quality badges.
10. **Notifications** (V5 caps and quiet hours): invite, bid received/countered/accepted,
    offer, funded, draft due (24 h before), draft submitted, revision requested, approved,
    publish window closing, live check failed, settle day result, holdback result, dispute.
11. **Privacy:** export and account deletion cover every V6 table; deleting a creator revokes
    and deletes social tokens; money, hire and dispute records are kept (V5 rule).
12. **Signals:** Opportunities/Explore events (impression, open, bid, apply, invite, hire,
    decline) go to the V5 discovery pipeline with the same budgets.
13. **V5 overlap:** V6 replaces V5's planned `SPONSORED` deal type (WP-M6.4); mark it
    superseded in the V5 ledger.

---

## 3. Creator channel profile and Explore

### 3.1 Public profile `ecomsbd.com/@handle` (V5 storefront grows into this)

- **Header:** cover image (or a featured video embed), avatar, name, handle, verified badges
  per platform (L1/L2), niches, district, languages, availability (`Open` / `Busy until …`),
  buttons **Hire**, **Invite to campaign**, **Save**, **Share**.
- **Stats strip (each with its source label):** followers per platform (verified or declared),
  median views of the last 10 videos per platform (verified only), engagement rate, completed
  hires, on-time rate, response time, rating, delivered sales (V5, banded, k ≥ 5).
- **Tabs:**
  1. **Home** — featured work, best results ("৳ sales generated", "views on sponsored work").
  2. **Videos** — portfolio grid of embedded videos (YouTube/FB/TikTok embeds) synced from
     connected channels + manually added links; sponsored ecomsbd work marked with results.
  3. **Rate card** — packages: format × platform → price/model, delivery days, revisions,
     extras (licence, rush). **Hire now** on each package.
  4. **Reviews** — double-blind (V5), per-hire tags (quality, on time, communication, results).
  5. **Shop** — V5 storefront deals.
  6. **About** — bio, audience (districts, gender/age split when API-connected; aggregates only),
     brands worked with (opt-in), equipment/style tags (e.g. "Bangla voiceover", "studio").
  7. **Media kit** — auto-generated shareable page + PDF (EN/BN) with verified stats.
- SEO: `ProfilePage` structured data; hreflang; OG image auto-rendered.

### 3.2 Seller Explore (`app.ecomsbd.com/creators/explore`, Flutter Creators → Explore)

- Card grid like channel cards: avatar, name, niches, platform icons with verified followers,
  median views, price-from, rating, reason chips.
- **Filters:** platform, niche, district, audience BD share (when known), followers range,
  median views range, price range, format, pricing model accepted, verified level, availability,
  language, gender, rating, on-time rate.
- **Sort:** Recommended (for the seller's products), Best value (conservative views per ৳),
  Most views, Top rated, Rising (growth), New.
- **Collections:** save to shortlists ("Eid campaign"), compare up to 4 side by side, "Similar
  creators", bulk **Invite to campaign**.

### 3.3 Creator Opportunities feed (Studio + app)

Campaigns matching the creator, ranked by reciprocal score (§4.4): card shows product, format,
budget range or fixed price, deadline, "fit" chips, number of bids banded ("< 5 bids"), seller
trust. Actions: **Apply / Bid**, Save, Not interested.


---

## 4. Intelligence: predictions, prices, matching

All models run inside V5 budgets (pure Python, nightly, ≤ 200 MB, cached) and only rank,
predict or advise (V6 invariant 8).

### 4.1 Predicted views per creator, platform and format

For each (creator, platform) take the verified views at day 7 of the last n ≤ 20 videos.
Model `ln(views) ~ Normal(μ, σ²)`. Prior from the creator's tier (platform × follower band ×
niche): `μ0` = median log-views of that tier, weight `n0 = 4` pseudo-videos. Posterior
`μ̂ = (n0·μ0 + n·mean(ln v)) / (n0 + n)`, `σ̂` = sample sd (tier sd when n < 3).
Report **median e^μ̂**, **P25 e^(μ̂ − 0.674σ̂)**, **P10/P90 e^(μ̂ ∓ 1.282σ̂)**. Format factor `f`
multiplies the median (dedicated 1.0, short ≈ platform short median ratio, mid-roll segment
= full-video views × segment retention prior 0.6, overlay = full-video views × on-screen share);
factors are learned per platform from settled hires once ≥ 30 exist.
Example (Appendix A.2): last 8 videos, tier prior ln(8,000) → median **12,883**, P25 9,832,
P10 7,709, P90 21,531.

### 4.2 Fair price and price advice

*Changed 2026-12-09 (operator): no manual seed table; benchmarks come from real market data only.*

Benchmarks per (platform, format, tier, niche), rebuilt nightly from three kinds of data point,
each turned into an effective CPM (paisa per 1,000 views):

| Data point | Weight | CPM |
|---|---|---|
| Published rate-card package (active, on a published card) | 1 | its terms over the creator's predicted content views (§4.1) |
| Accepted bid (the agreed terms, after any counter) | 2 | the same conversion |
| Settled hire | 3 | `gross / V_settle × 1000` |

A CPM rate is its own CPM; a flat price, or a flat base plus its CPM part up to the cap (as
settlement pays it), is divided by the predicted content views; a hybrid counts its base part;
CPC, CPA and UGC licences have no views and count nothing. A bid whose hire settled counts once,
as the settled hire. Only platforms with an API count (views to price against). Median and
P25–P75 are weighted; the median is shrunk to the platform-format median (weight 10 data points).
Cells are kept at (platform, format, tier, niche), (…, tier, `*`) and (platform, format, `*`,
`*`); the finest level with **≥ 30 data points** answers. **Below 30 there is no band**: the
creator's fair range and the seller's budget advisor are hidden and show "not enough data yet".
- **Creator bid advisor:** "Fair range for you: ৳X–৳Y" = predicted median views × benchmark
  CPM band (P25–P75), with acceptance-probability hint from past bids. Without a band: "not
  enough data yet" (the predicted views still show; they are not a price).
- **Seller budget advisor:** budget → expected views (P10–P90), number of creators it buys,
  clicks, orders — only when the brief's platform-format cell has ≥ 30 data points. Each rate
  needs 30 data points too: clicks per view from ≥ 30 settled hires with verified clicks, orders
  per click from ≥ 30 clicks (the shop's own deals, else the network's; V5 counters); a line
  without them shows "not enough data yet". Value Score (§4.3) leaves an unknown rate out (it is
  the same for every bid of one brief, so the order does not change); a CPC bid needs clicks per
  view and stays unscored without it.

### 4.3 Bid ranking for the seller (Value Score)

For objective `AWARENESS`: `VS = P25_views × R / price`; `TRAFFIC`: expected clicks;
`SALES`: expected delivered orders × Md (V5). `R` = reliability =
`WilsonLB(on-time) × WilsonLB(completed)` (min 0.5 for new creators, labelled "new"). The bid
table shows price, predicted views (P10–P90), conservative views per ৳, VS rank, rating,
on-time, sample links, and badges ("Best value", "Safest", "Most reach").
Example (A.3): A ৳5,000 with P25 40,000, R 0.92 → 7.4 views/৳; B ৳3,000, 18,000, 0.80 → 4.8;
C ৳8,000, 90,000, 0.70 → 7.9. C is best value but riskier; A is "Safest".

### 4.4 Matching (reuses V5 discovery)

- **Creator → campaign (Opportunities):** score = `P(apply) · P(hire | apply) · E[earnings]`
  (reciprocal; V5 Stage A/B heads with new labels), with eligibility filters from the brief and
  V5 re-ranking (diversity, exploration slots for new campaigns, congestion: campaigns with
  many bids are demoted for new viewers).
- **Campaign → creators (Recommended for this brief):** `P(accept invite) · VS · fit`, MMR across
  niches/platforms; "Invite top 10" with V5 caps.
- **Profile → similar creators:** sketch neighbours over portfolio-text + niche embeddings.

### 4.5 Budget optimizer for multi-creator and swarm campaigns

Choose creators S maximising `F(S) = Σ value(c) − overlap penalty` subject to
`Σ price(c) ≤ B`. Audience overlap makes F submodular (diminishing returns). Use the
**cost-effective lazy greedy (CELF)**: run greedy by value/price and greedy by value, return the
better — a guaranteed ≥ ½(1 − 1/e) ≈ 0.32 of the optimum (Leskovec et al., KDD 2007), in
practice near-optimal. Overlap proxy = same district + same niche + shared audience platform
(0.0–0.5 penalty). Shown as "Suggested team" the seller can edit.

### 4.6 Content helpers (LLM, strict schemas, `ai_usage` metered)

`BriefV1` (from product + objective → key messages, hooks, do/don't, Bangla CTA, hashtags),
`ScriptV1` (creator: 30/60/90 s Bangla script with segment timestamps), `PitchV1` (creator's
bid pitch draft), `ReviewNotesV1` (seller: turn rough feedback into clear revision notes). Text
from the other party is data, never instructions.

---

## 5. Creative and engaging features

| Feature | What it does | Phase |
|---|---|---|
| **Overlay Studio** | generates lower-third, corner badge, top banner and end-card PNGs (1920×1080 and 1080×1920, transparent) from the listing photo, price, promo code and a QR to `/go/{code}`; Bangla fonts already in the app; "how to add in CapCut" guide | H3 |
| **Campaign templates** | Eid, Puja, Pohela Boishakh, Winter, 11.11, New launch, Clearance — pre-filled briefs and formats | H2 |
| **Live campaign dashboard** | views ticker from snapshots, clicks and orders in realtime (V5 realtime), spend vs result, ROI per creator | H3 |
| **Media kit** | one-tap shareable page + PDF with verified stats | H1 |
| **Rate card with "Hire now"** | Fiverr-style packages on the profile | H1/H2 |
| **Shortlists and compare** | seller collections, compare 4 creators | H1 |
| **Swarm campaigns** | one brief, fixed price, N slots, auto-accept qualified creators | H4 |
| **Badges** | Verified views, Top rated, On-time pro, Rising, Live seller | H1/H4 |
| **Niche leaderboards** | monthly, by verified sponsored views and delivered sales, opt-in | H4 |
| **Spotlight** | weekly "Rising creators" rail on Explore (exploration for new supply) | H4 |
| **AI brief / script / pitch / review notes** | §4.6 | H2/H3 |
| **Smart reminders** | draft due, review due, publish window, settle day, recheck — push + inbox | H2 |
| **Result cards** | auto image "This Short sold 47 orders" for the creator to share (opt-in, seller consent) | H4 |

---

## 6. Architecture

### 6.1 Modules (backend `app/`)

| Package | Owns |
|---|---|
| `campaigns` | briefs, templates, visibility, applications, bids, counters, shortlists, swarm slots |
| `hires` | hire lifecycle, deliverables, revisions, SLA timers, publish + live check, settlement (`settlement.settle()` pure), cancellations, licences, kill fees |
| `social` | `SocialPlatform` port + YAML manifests, adapters (`youtube_public`, `meta_page`, `instagram`, `tiktok`), OAuth connections (encrypted tokens, refresh), portfolio sync, quota buckets |
| `metrics` | snapshot scheduling, append-only snapshots, verification levels, view-integrity rules, recheck |
| `creator_profiles` (extends V5 `creators`) | channel profile, rate cards, media kit, portfolio items, availability, brands |
| `overlay_studio` | overlay templates (SVG with slots: photo, title, price, code, QR) and asset records; PNGs are rendered on the client (web canvas, Flutter `RepaintBoundary.toImage`) so the server needs no image library |
| `discovery` (V5) | new surfaces `OPPORTUNITIES`, `CAMPAIGN_CREATORS`, `EXPLORE`, models for views/price/acceptance |
| `market_ledger` (V5) | new entry kinds for hires |
| `disputes` (V5) | new types `DELIVERABLE_QUALITY`, `NOT_PUBLISHED`, `REMOVED_EARLY`, `METRICS` |

### 6.2 `SocialPlatform` port

```python
class SocialPlatform(Protocol):
    code: str                                   # "youtube", "facebook_page", "instagram", "tiktok"
    manifest: PlatformManifest                  # loaded from social/manifests/<code>.yaml
    async def resolve(self, url: str) -> ContentRef            # id, kind, owner channel id
    async def read_stats(self, refs: list[ContentRef]) -> list[StatsReading]   # batched
    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats
    async def recent_items(self, conn: Connection | None, channel_id: str, limit: int) -> list[ContentRef]
```

Manifest keys: `verified_views`, `needs_connection`, `account_types`, `batch_size`,
`quota_cost`, `audience_breakdown`, `embed`, `rate_limit`. **Ownership check:** a deliverable
link must resolve to a channel the creator has proven (connected via OAuth, or for YouTube
public: a one-time code placed in the channel description/about or a video description,
checked by the API).

### 6.3 Data model (new tables; all V5 conventions, portable, RLS, realtime mapped)

`campaigns` (T seller) · `campaign_items` (T seller: product/listing, format, platforms) ·
`campaign_invites` (P) · `campaign_applications` (P) · `campaign_bids` (P: terms JSON,
`version`, `state`, `edit_count`) · `campaign_counters` (P) · `seller_shortlists` (T seller) ·
`seller_shortlist_items` (T seller: creator tenant id, note) · `swarm_slots` (P) ·
`hires` (P: `campaign_id` nullable, `source` `BID|APPLICATION|RATE_CARD|CUSTOM|SWARM`, `terms`
JSON frozen, `pricing_model`, `state`, `protection` `ESCROW|DIRECT_UNPROTECTED`, SLA dates,
`licence`, `v5_contract_id` nullable, `version`) · `hire_deliverables` (P: format, platform,
`draft_url`, `published_url`, `content_ref` JSON, timestamps JSON, `disclosure_confirmed`,
`revision_count`, `state`) · `hire_events` (P, append-only) · `hire_settlements` (P: quote JSON,
amounts, holdback, recheck result) · `social_connections` (T creator: platform, external
account id, token enc, scopes, status, expires_at) · `social_channels` (T creator: platform,
channel id, handle, followers, verified_level, ownership proof) · `portfolio_items` (T creator:
content ref, title, thumbnail url, stats JSON, sponsored flag, `hire_id`) ·
`metric_snapshots` (S: content ref, platform, source level, views, likes, comments, shares,
raw JSON hash, read_at) · `metric_flags` (P) · `rate_cards` (T creator) · `rate_card_packages`
(T creator) · `media_kits` (T creator) · `price_benchmarks` (S) · `creator_metric_models` (S:
μ̂, σ̂, n per creator-platform) · public projection additions to `market_public_creators`
(stats with source labels, rate-card "from" price, badges).
Changes to V5 tables: nullable `hire_id`/`campaign_id` on `market_threads`,
`market_tracking_links`, `market_promo_codes`, `market_reviews`; `creator_profiles` +
`max_active_hires`, `availability_status`, `available_from`, `adult_attested_at`.
Retention: bids/applications that never became hires are deleted 180 days after the campaign
closes; hires, events, settlements and snapshots per §1.4 are kept.

Migrations: `a60001` (H0) … `a66001` (H6), chained from the real head.

### 6.4 API (under `/v1`; seller `[hire.manage]`/`[hire.money]`, creator, both, public)

| Method | Path |
|---|---|
| GET | `/public/creators/{handle}` (channel profile), `/public/creators/{handle}/videos`, `/public/creators/{handle}/media-kit` |
| GET/POST/PATCH | `/campaigns`, `/campaigns/{id}`, `/campaigns/{id}/publish`, `/close`, `/cancel` [seller] |
| GET | `/campaigns/{id}/bids` (table with predictions), `/campaigns/{id}/recommended-creators`, `/campaigns/{id}/team-suggestion?budget=` [seller] |
| POST | `/campaigns/{id}/invites`, `/bids/{id}/shortlist`, `/bids/{id}/counter`, `/bids/{id}/decline`, `/bids/{id}/accept` → hire [seller] |
| GET | `/opportunities` (feed), `/campaigns/{id}` (creator view) [creator] |
| POST/PATCH | `/campaigns/{id}/applications`, `/campaigns/{id}/bids`, `/bids/{id}` (one edit), `/bids/{id}/withdraw` [creator] |
| GET/POST | `/creators/explore` (filters, sort), `/shortlists`, `/shortlists/{id}/items`, `/creators/compare?ids=` [seller] |
| POST | `/hires` (direct: rate-card package or custom offer) [seller]; `/hires/{id}/accept`, `/decline` [creator] |
| POST | `/hires/{id}/fund` [hire.money] · `/hires/{id}/drafts` [creator] · `/hires/{id}/drafts/{d}/approve` · `/request-revision` [seller] · `/hires/{id}/publish` [creator] · `/hires/{id}/cancel` [either, rules] |
| GET | `/hires`, `/hires/{id}` (timeline, metrics, settlement) [both] |
| GET/POST/DELETE | `/social/connections` (OAuth start/callback per platform), `/social/channels/{id}/verify-ownership` [creator] |
| GET/PUT | `/rate-card`, `/media-kit`, `/portfolio` [creator] |
| POST | `/ai/brief`, `/ai/script`, `/ai/pitch`, `/ai/review-notes` [metered] |
| POST | `/overlays` (generate assets for a hire/listing) |
| GET | `/campaigns/{id}/dashboard` [seller] |
| Admin | metric flags review, price benchmarks (read only), platform manifest status, quota usage |

Outbox topics (each with handler): `campaign.changed`, `bid.changed`, `hire.changed`,
`deliverable.changed`, `metrics.snapshot_due`, `hire.settled`. Public API webhooks:
`hire.started`, `hire.published`, `hire.settled`.

### 6.5 Jobs

| Job | When | Does |
|---|---|---|
| `metrics_snapshot` | every 30 min, picks due readings | batched API reads within quota buckets |
| `hires_sla` | every 15 min | expiries, auto-approve, late flags, reminders |
| `hires_settle` | every 30 min | settle-day settlements, +30 d rechecks |
| `social_token_refresh` | hourly | refresh/expire connections, notify creator |
| `portfolio_sync` | nightly 01:30 | recent items + stats per connected channel |
| `creator_metric_models` | nightly 02:15 | μ̂/σ̂ per creator-platform, tiers |
| `price_benchmarks` | nightly 02:45 | CPM/price medians with shrinkage |
| `metrics_integrity` | hourly | VIEW_SPIKE, ENGAGEMENT_ANOMALY, REGION_MISMATCH |
| `metrics_retention` | nightly | snapshot thinning per §1.4 |
| `campaign_digest` | 10:00 | new opportunities for creators, bids waiting for sellers |

### 6.6 Flags and config

Flags (default off): `hire_enabled` (TENANT), `hire_campaigns_enabled`, `hire_direct_enabled`,
`hire_swarm_enabled`, `hire_cpm_enabled`, `social_youtube_enabled`, `social_meta_enabled`,
`social_tiktok_enabled`, `hire_direct_unprotected_enabled`, `overlay_studio_enabled`,
`creator_explore_enabled`, `hire_ai_helpers_enabled`.

Config: `HIRE_FEE_SELLER_BPS_FREE=1000`, `_STARTER=800`, `_PRO=500`, `HIRE_FEE_CREATOR_BPS=500`,
`HIRE_DIRECT_MAX_PAISA=1000000`, `HIRE_CPM_HOLDBACK_BPS=2000`, `HIRE_RECHECK_DAYS=30`,
`HIRE_RECHECK_DROP_BPS=1000`, `HIRE_REVIEW_HOURS=72`, `HIRE_ACCEPT_HOURS=48`,
`HIRE_KILL_FEE_BPS=3000`, `HIRE_MAX_REVISIONS=2`, `YOUTUBE_API_KEY` (REQUIRED WHEN
social_youtube_enabled), `YOUTUBE_DAILY_UNIT_BUDGET=5000`, `META_APP_ID/SECRET`,
`TIKTOK_CLIENT_KEY/SECRET` (REQUIRED WHEN their flags), `SOCIAL_TOKEN_ENC_KEY`.

Entitlements: `hire_active_campaigns` (FREE 1 · STARTER 5 · PRO unlimited),
`hire_ai_monthly`, `creator_explore_advanced_filters` (STARTER+), `hire_swarm` (PRO).

---

## 7. UX flows (key screens; EN/BN; 360×800; V5 §5 principles)

**Seller — Create campaign (5 steps):** product → objective → formats & platforms (cards with
pictures of each placement: mid-roll, lower-third, corner, banner, short, story, live, UGC) →
budget & pricing (advisor shows expected views/clicks/orders and how many creators) → brief
(AI draft, editable) → publish or invite. **Bids screen:** sortable table/cards with VS badges,
P10–P90 view bars, compare drawer, Counter/Shortlist/Hire. **Hire page:** timeline (offer →
funded → draft → approved → live → measuring → settled), draft viewer (embedded link),
approve / request revision with AI review notes, live dashboard.

**Creator — Opportunities → Bid sheet** (format, model, price with fair-range slider, delivery
date, pitch with AI draft, samples from portfolio) → **My hires** (to-do per state, countdowns)
→ **Deliver** (paste draft link, timestamps for segments/overlays) → **Publish** (paste live
link, disclosure tick) → **Earnings** (V5 money screens with hire rows).

**Profile editor:** connect platforms (one-tap OAuth; YouTube ownership code), choose public
stats, build rate card, pick featured videos, generate media kit.

---

## 8. Phases and work packages

Branches `v6/h0` … `v6/h6`; migrations `a60001` … `a66001`. Start after V5 G-M7.

### Phase H0 — Foundations (`a60001`)
#### WP-H0.1 — Docs, ADRs, ledger
ADR 0009 "Paid creator work: hires, verification ladder, CPM only with API views";
ADR 0010 "SocialPlatform port and manifests"; ledger `docs/build/PROGRESS_V6.md` (§9);
mark V5 WP-M6.4 (`SPONSORED`) as superseded by V6 in `PROGRESS_V5.md`.
#### WP-H0.2 — Formats, pricing terms, settlement engine
`formats.yaml`; Pydantic terms per model; pure `settle()` with ≥ 150 table-driven cases
(caps, thresholds, guarantees, holdback, recheck reduction, CPC bot exclusion, hybrid with CPA,
rounding exact); fee calculation.
#### WP-H0.3 — Flags, permissions, entitlements, config, error codes, realtime topic `HIRE`.

### Phase H1 — Profiles, social connections, Explore (`a61001`)
#### WP-H1.1 — SocialPlatform port + YouTube public adapter
Manifest, URL resolver (watch, shorts, youtu.be), batched `videos.list` statistics, channel
stats, ownership verification by code, quota bucket and alerting; fakes for all platforms.
#### WP-H1.2 — Meta (FB Page, IG) and TikTok adapters
OAuth flows, encrypted tokens, refresh, manifests; tests with recorded fixtures only;
`BLOCKED: META_APP_REVIEW_REQUIRED` / `BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED` for live use.
#### WP-H1.3 — Channel profile, portfolio, rate card, media kit
Public profile page tabs (§3.1), portfolio sync job, rate-card editor, media kit page + PDF,
stats with source labels, projection whitelist test.
#### WP-H1.4 — Explore, shortlists, compare
Filters/sorts (§3.2), Explore ranking surface, collections, compare view; web + Flutter.

**Gate G-H1:** a creator connects YouTube (ownership verified), portfolio shows verified
views, rate card live on `/@handle`; a seller filters Explore, shortlists and compares; no
private field leaks (test).

### Phase H2 — Campaigns, bids, direct hire (`a62001`)
#### WP-H2.1 — Campaigns and templates (brief, visibility, requirements, timeline, brief moderation §2.10.5).
#### WP-H2.2 — Applications, sealed bids, counters, bid caps, shortlist; bid table with predictions placeholder (filled in H5).
#### WP-H2.3 — Hires: lifecycle to `FUNDED/CONFIRMED`, direct hire from rate card/custom offer, SLA timers, notifications, realtime to both parties; §2.10 items 1–4, 7–8 and 10 (threads, per-hire link + code, capacity, 18+ attestation, funding rules, DIRECT eligibility, notifications).
#### WP-H2.4 — AI brief and pitch helpers (metered, schemas, fakes).
#### WP-H2.5 — UI: seller wizard, bids screen, hire page; creator Opportunities (interim: newest + eligibility), bid sheet, My hires.

**Gate G-H2:** brief → 3 bids → counter → hire → funded (fake rail) end to end on web and phone;
sealed-bid isolation test (creator never sees others' bids).

### Phase H3 — Deliverables, verification, settlement (`a63001`)
#### WP-H3.1 — Deliverables: drafts, revisions (≤ 2), auto-approve, publish, live check (API or seller confirmation §2.10.6), disclosure tick, ownership match, `min_live_days`.
#### WP-H3.2 — Overlay Studio: templates, client-side PNG rendering (web + Flutter), QR to `/go/{code}`, 16:9 and 9:16 sizes, CapCut guide.
#### WP-H3.3 — Metrics: snapshot scheduler, append-only snapshots, verification levels, integrity rules, retention thinning.
#### WP-H3.4 — Settlement + money: `hires_settle`, holdback, recheck, kill fees, refunds, ledger entry kinds, DIRECT-Unprotected milestones, ESCROW via V5 rail (fake until partner).
#### WP-H3.5 — Disputes for deliverables; live campaign dashboard; AI script and review notes.

**Gate G-H3:** with fake platform readings: CPM hire settles at day 7, holdback released or
reduced at +30 d exactly as A.1; removed video → dispute; ledger property tests still balanced.

### Phase H4 — Swarm, gamification, growth (`a64001`)
Swarm campaigns with fixed slots and auto-accept; badges; niche leaderboards; Spotlight rail;
result cards; campaign templates for the BD calendar.

### Phase H5 — Intelligence (`a65001`)
#### WP-H5.1 — View prediction (§4.1) + tiers; bid table fills P10–P90.
#### WP-H5.2 — Price benchmarks from market data + creator bid advisor + seller budget advisor (§4.2).
#### WP-H5.3 — Value Score ranking (§4.3) and CELF team suggestion (§4.5) with tests against brute force on ≤ 12 creators (greedy ≥ ½(1−1/e) of optimum on every random case).
#### WP-H5.4 — Opportunities and campaign-creator surfaces in V5 discovery; simulator extension (synthetic creators with latent view distributions) with gates: VS ranking beats price-only and followers-only ordering on delivered value by ≥ 10%.

### Phase H6 — Hardening (`a66001` only if needed)
Quota/load tests, runbooks for every job and adapter, kill switches, legal drafts (sponsorship
terms, UGC licences, disclosure guide) EN/BN "pending legal review", privacy export/delete
for V6 tables and token revocation (§2.10.11), reviews and discovery signals (§2.10.9, 12),
public webhook topics + `docs/PUBLIC_API.md` + SDK event types, pilot plan with stop rules.

**Gate G-H6 (go-live):** operator items done or deferred; pilot: ≥ 5 sellers, ≥ 30 creators,
≥ 10 hires settled (≥ 3 CPM on YouTube), zero ledger invariant failures.

---

## 9. Ledger template — `docs/build/PROGRESS_V6.md`

Same structure as V5 §11 with rows WP-H0.1 … WP-H6, gates G-H1, G-H2, G-H3, G-H6, plus
tables "Platform approvals" (YouTube key, Meta review, TikTok approval: status/date) and
"Quota usage" (daily units used / budget).

---

## 10. Operator checklist (Rabbi)

- [ ] Google Cloud project + **YouTube Data API key** (free; restrict the key to the API and
      the server) → secret group `YOUTUBE_API_KEY`. Unblocks verified YouTube CPM on day one.
- [ ] **Meta App Review** for `pages_read_engagement`, `read_insights`,
      `instagram_business_manage_insights` (or the Facebook-Login variants) → unblocks FB Page/IG
      verified views.
- [ ] **TikTok developer app** with Login Kit + Display API approval (`user.info.basic`,
      `video.list`) → unblocks TikTok verified views.
- [ ] **Payment partner** (same as V5 ESCROW) — protected hires need it; until then only
      DIRECT-Unprotected up to ৳10,000 per hire.
- [ ] Confirm fees (H10), kill fee 30%, holdback 20%, recheck 30 days, DIRECT cap.
- [ ] Legal: sponsorship terms, UGC licence texts, disclosure guidance per platform, tax/VAT
      treatment of sponsorship payments (TDS on creator service fees).
- [ ] Pilot: 5 sellers, 30 creators (YouTube-heavy first, then FB Pages after Meta review).

---

## 11. Run prompts

**Before Prompt A:** V5 G-M7 met. Put this file in the repo root as
`ECOMSBD_V6_CREATOR_HIRE_SPEC.md`.

### Prompt A (first V6 session)

```text
You are building ecomsbd V6 (Creator Hire & Sponsored Content). Spec: the file
ECOMSBD_V6_CREATOR_HIRE_SPEC.md in the repo root. V5 must be live (G-M7 met in
docs/build/PROGRESS_V5.md); if not, stop and tell me.

SETUP (skip what is done): move the spec to docs/V6_CREATOR_HIRE_SPEC.md unchanged;
create branch v6/h0 from the latest main; create docs/build/PROGRESS_V6.md from §9;
commit both on v6/h0.

STARTUP: read §1 of the V6 spec and §1 (1.1–1.7) of docs/V5_CREATOR_MARKETPLACE_SPEC.md,
and V4 §1.6 (search headings only). Read PROGRESS_V6.md, take the first WP that is TODO,
IN_PROGRESS or PARTIAL, read only that WP and the sections it names. Run `alembic heads`
before any migration and chain from the real head.

RULES: V4 §1.6 loop and hard rules; V5 + V6 invariants and locked decisions are final;
flags default off; ports + fakes + BLOCKED for anything needing my approvals (Meta,
TikTok, payment partner, YouTube key); no production changes; push branches, I open PRs.
Checkpoint after 2 WPs or before context gets long. Chat: 3 lines per WP.

Start with SETUP.
```

### Prompt B (every next session)

```text
Continue ecomsbd V6. Read §1 of docs/V6_CREATOR_HIRE_SPEC.md, §1 (1.1–1.7) of the V5
spec and docs/build/PROGRESS_V6.md. Resume the "Now" WP at its step; read only that WP
and the sections it names. Follow V4 §1.6. Checkpoint after 2 WPs. Chat: 3 lines per WP.
```

---

## Appendix A — Checked numbers

**A.1 CPM settlement.** rate ৳150/1,000, cap ৳8,000, V7 = 42,300 → gross
`min(8,000, 150 × 42.3)` = **৳6,345**; holdback 20% = ৳1,269; paid now ৳5,076.
Recheck V30 = 40,100 → drop 5.2% < 10% → holdback released. If V30 were 36,000 (−14.9%),
holdback = 1,269 × 36,000/42,300 = ৳1,080 (floor to paisa).

**A.2 View prediction.** Last 8 videos: 12,000, 18,500, 9,400, 25,000, 15,200, 31,000,
11,800, 17,600 → sample median of logs e^μ = 16,349; tier prior ln(8,000) with n0 = 4 →
posterior median **12,883**, P25 9,832, P10 7,709, P90 21,531 (shrinkage keeps one lucky
video from inflating price advice).

**A.3 Value Score (awareness).** P25 views × reliability / price:
A ৳5,000 · 40,000 · 0.92 → 7.4 views per ৳ ("Safest"); B ৳3,000 · 18,000 · 0.80 → 4.8;
C ৳8,000 · 90,000 · 0.70 → 7.9 ("Best value", higher risk).

**A.4 CELF guarantee.** For monotone submodular F under a budget, the better of
(greedy by marginal value per ৳) and (greedy by marginal value) achieves
≥ ½(1 − 1/e) ≈ 0.316 of the optimum (Leskovec et al., *Cost-effective outbreak detection
in networks*, KDD 2007). The test compares against brute force on small instances.

**A.5 Quota.** 10,000 units/day; one `videos.list` call = 1 unit for up to 50 videos →
budget 3,000 units ≈ 150,000 readings/day; 1,000 live deliverables × 8 readings ≈ 160
units/day.

**What is proven and what is not.** Settlement amounts are exact by construction and tested;
the CELF bound is a theorem; predictions are statistical estimates shown with ranges; real
uplift is measured in the pilot (G-H6), not proven in advance.
