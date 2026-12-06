# ADR 0009 — Paid creator work: hires, verification ladder, CPM only with API views

Status: Accepted · 2026-12-07 · V6 WP-H0.1

## Context

V5 pays creators a commission on delivered orders. Sellers also want to pay creators for
work whose value is not an order: a segment inside a video, an overlay banner, a Short, a
live session, ready-to-use ad files. That money is paid for **views, clicks or the work
itself**, and the platform has to decide when a creator has earned it. Views are the hard
part: only some platforms report them through an API, a screenshot proves nothing, and a
platform may later remove invalid views.

V5 also planned a `SPONSORED` deal type (WP-M6.4): a flat fee on a commission contract,
approved by the seller. It covers one format, has no measurement and no bids.

## Decision

1. **A paid job is a Hire** (V6 H1): a `PartyOwned` row between one seller and one creator
   (ADR 0007), with frozen terms, a pricing model (`FLAT`, `CPM`, `FLAT_PLUS_CPM`, `CPC`, `CPA`,
   `HYBRID`) and a protection (`ESCROW` or `DIRECT_UNPROTECTED`). A **Campaign** is the
   seller's brief that produces many hires; a direct hire has no campaign. V5 commission
   contracts stay separate: the CPA part of a hire creates a V5 contract and runs through the
   V5 commission engine.
2. **Verification ladder** (V6 §2.4): L0 creator-reported, L1 public API without a login
   (YouTube), L2 creator-connected API (Facebook Page, Instagram professional, TikTok), L3
   ecomsbd-tracked (clicks, orders). Every metric reading is an append-only snapshot row with
   its source level, time and raw value.
3. **CPM only with API views** (V6 H3, invariant 1). A CPM amount settles only from L1/L2
   snapshots. CPM is offered only for (platform, account type) pairs whose manifest declares
   `verified_views: true` and whose connection is live (ADR 0010). Everything else is FLAT,
   CPC, CPA or hybrids of those.
4. **One pure settlement function**, `hires.settlement.settle()`, computes every amount from
   the frozen terms and the snapshots, clicks and orders; amounts are never typed by hand and a
   correction is a new adjustment row (V6 invariant 5). Views are read on the settle day
   (7, 14 or 30 days after publish); 20 % of a CPM amount is held to a +30-day recheck and
   reduced pro rata when views fell more than 10 % (H4).
5. **Money before work** (invariant 3): a FLAT or CPM hire is funded in ESCROW before the creator
   starts. Until a payment partner is live, hires run DIRECT-Unprotected with milestone
   confirmations, capped per hire, both sides opting in (H5).
6. **ML ranks and predicts; rules decide money** (ADR 0008 holds): predicted views, price
   advice and bid ranking never change an amount.
7. V6 **supersedes V5's `SPONSORED` deal type** (V6 §2.10.13). Sponsorships made under V5
   keep running to their end on the V5 code path; new paid work is a hire.

## Consequences

- At launch CPM exists only on YouTube (public stats with an API key); Facebook Pages,
  Instagram and TikTok gain CPM when their app reviews pass, without a code change to money.
- Settlement is reproducible from stored rows: a dispute or audit re-runs `settle()` on the
  same snapshots and gets the same paisa.
- Hire money uses new market-ledger entry kinds (`HIRE_FUND`, `HIRE_RELEASE`, `HIRE_HOLDBACK`,
  `HIRE_REFUND`, `HIRE_KILL_FEE`) and keeps V5's balanced-books invariant.
