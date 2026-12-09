# V6 Creator Hire: security, abuse and privacy review (WP-H6.6)

Reviewed 2026-12-09 on branch `v6/h6`, against V5's review
(`docs/V5_SECURITY_PRIVACY_REVIEW.md`), which still holds for everything V6 reuses (the
public guard, `/go`, deal chat masking, the market ledger, the outbox). Only what V6 adds
is here. Every claim names the test that checks it.

## 1. Endpoints that face the outside

| Endpoint | Gate | Limit | Abuse handling |
|---|---|---|---|
| `GET /v1/public/creators/{handle}` (+ `/videos`, `/media-kit`, and under `/v1/public/market/creators`) | V5 public guard (`market_public_enabled`, `MARKET_IP_HASH_KEY`); `hire_enabled` for the creator, checked on every read | V5's 120/min per visitor | Reads only `market_public_creators` (whitelisted columns; `test_channel_profile`: no private key at any depth); the hire record from k = 5, no review text, shop or job (`test_hire_reviews`) |
| `GET /v1/social/oauth/{meta\|tiktok}/callback` | no session: the one-use `state` names the workspace | — | Unknown, replayed or wrong-provider `state` → "expired" redirect; tokens encrypted per row, never in a response or log (`test_social_connected`) |
| `/go/{code}` on a hire's own link | V5 `/go` | V5 | A click pays only CPC terms, counted as human clicks (bots out) up to the cap (`test_hire_settlement`) |
| `POST /v1/hire/events` (new) | a signed-in creator or shop with `hire_enabled` | V5's batches/min per workspace, ≤ 50 events, 2 client types | Each kind reports only its own lists; unknown campaigns and handles count nothing; dedupe by event id; the V5 buffer cap (`test_hire_signals`) |
| `GET /v1/creators/explore` | shop, `creator_explore_enabled`, `hire_enabled` | **New:** 60/min per shop | Public projections only; advanced filters by plan (`test_creator_explore`, `test_hire_signals`) |
| Outbound webhooks `hire.*` (new) | the shop's own endpoints | V5 delivery | Identifiers and states only (`DATA_FIELDS`), never an amount; once per endpoint and event (`test_hire_launch`) |

### Findings

1. **Explore had no per-shop limit** (low): a shop could page every creator with every
   filter. The data are public projections, but bulk copying is scraping. Fixed: 60
   requests a minute per shop (`EXPLORE_PER_MINUTE`).
2. **The nightly portfolio sync could use the whole portfolio quota** (medium, found by
   the WP-H6.5 bench): with 1,000 channels it spent all 2,000 units, so creators adding or
   proving a channel later that day were refused. Fixed: the sync stops 500 units short
   (`PORTFOLIO_RESERVE_UNITS`, `test_hire_capacity`).
3. **Provider-side token revocation** (open, blocked): deleting a workspace deletes its
   tokens from our database, but does not call Meta's or TikTok's revoke endpoints; the
   tokens die when they expire (TikTok access tokens in a day). Those calls are
   unverified contracts until the app reviews pass (META_APP_REVIEW_REQUIRED,
   TIKTOK_APP_APPROVAL_REQUIRED); add them with the live adapters.

## 2. Money and identity edges

- **Sealed bids:** another creator learns nothing of a bid on 8 routes (`test_hire_bids`).
- **Party isolation:** every hire table is `PartyOwned` with RLS; outsiders get 404
  (each H2-H4 suite). Hire reviews live on the V5 review table, readable by the two
  parties; a third workspace gets 404 (`test_hire_reviews`).
- **Amounts:** only `settle()` / `recheck()` decide them; disputes write new entries;
  ledger invariants after every money step (G-H3, `test_hire_settle`, `test_hire_disputes`).
- **Self-deal and age:** shops and creators with one owner cannot hire each other; paid
  work needs the 18+ attestation (`test_hires`).
- **Deletion with money in flight** decides nothing about the money: unstarted work is
  called off with a full refund, work under way runs on (`test_hire_launch`).
- **Signals never move money:** hire events only feed counters and ranking; no sample is
  stored for briefs (V5 invariant 6, V6 invariant 8).

## 3. Privacy

| Right | Shop workspace | Creator workspace |
|---|---|---|
| Export | **New:** `HIRES` (campaigns and hires with the creator's handle, price, fee, settled, returned; plan's CSV export) | **New:** `CREATOR_HIRES` (hires and bids, the creator's net, settlements, posts) and `CREATOR_CHANNELS` (channels, portfolio, packages), any plan |
| Delete | **New:** campaigns cancelled (or closed while a hire runs), hires before a draft cancelled with a full refund, shortlists deleted, its change requests and counter messages erased | **New:** social connections and tokens deleted, channels, portfolio, rate card, media kit and view models deleted, open bids withdrawn and pitches erased, draft notes erased, what shops saw of the creator deleted, unstarted hires declined or cancelled |
| Kept | Hires, readings, settlements, disputes, review stars (records of money) | Same |

The deletion screen lists the V6 parts when hires are on for the workspace
(`/v1/account/privacy`). Draft texts: `docs/legal/V6_PRIVACY_ADDENDUM_DRAFT.md`.

## 4. Open items for the operator

- [ ] Legal review of the four V6 drafts in `docs/legal/` (sponsorship terms, UGC
      licences, disclosure guide, privacy addendum), with the tax and VAT treatment of
      creator service fees (TDS).
- [ ] Provider-side token revocation when the Meta and TikTok apps are approved (finding 3).
- [ ] The YouTube key restricted to the YouTube Data API and the server's addresses.
