import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  draftFromListing,
  effectLines,
  emptyDraft,
  firstProblem,
  keptParts,
  listingPatch,
  listingsBn,
  listingsEn,
  pctText,
  resumeEdit,
  stepProblem,
  termsChanged,
  termsFields,
  termsPayload,
} from '../lib/listings.ts';

/** QA-03, QA-04, QA-07: the listing wizard's draft. */

const TERMS = {
  schema: 1,
  scope: 'WHOLE_ORDER',
  basis: 'PERCENT',
  rate_bps: 1250,
  fixed_paisa_per_unit: null,
  tiers: [
    { min_delivered_in_month: 10, rate_bps: 1500 },
    { min_delivered_in_month: 20, rate_bps: 1775 },
  ],
  cap_paisa_per_order: 20_050,
  new_customer_bonus_paisa: 2_525,
  customer_discount_bps: 550,
  attribution_window_days: 14,
  hold_days_override: 21,
  samples_allowed: true,
  valid_from: null,
  valid_until: '2027-06-30T18:00:00Z',
  eligibility: { min_level: 1, districts: ['Dhaka', 'Khulna'] },
};
const listing = (over = {}) => ({
  id: 'l1',
  product_id: 'p1',
  title_en: 'Kurti',
  display_price_paisa: 245_000,
  status: 'ACTIVE',
  deal_mode: 'APPROVAL',
  terms: structuredClone(TERMS),
  auto_approve: { niches: ['kids'], platforms: [], min_followers: 500, min_level: 2 },
  destination: 'FORM',
  destination_url: null,
  max_creators: 12,
  ends_at: '2027-01-10T18:30:00Z',
  brief: { points: ['Soft cotton'], do: 'Show the fabric', dont: null, hashtags: ['#kurti'] },
  ...over,
});
/** What this browser keeps and reads back when the page opens again. */
const reopen = (draft, now = listing()) => resumeEdit(JSON.stringify(draft), now);

test('QA-03: a listing that was only opened sends nothing', () => {
  for (const d of [draftFromListing(listing()), reopen(draftFromListing(listing()))]) {
    assert.deepEqual(termsPayload(d), TERMS);
    assert.equal(termsChanged(d), false);
    assert.deepEqual(listingPatch(d), {});
  }
});

test('QA-03: another field edited: only that field is sent, the contract is not', () => {
  const d = reopen({ ...draftFromListing(listing()), points: ['Soft cotton', 'New colours', ''] });
  assert.deepEqual(listingPatch(d), {
    brief: { points: ['Soft cotton', 'New colours'], do: 'Show the fabric', dont: null, hashtags: ['#kurti'] },
  });
  assert.equal(termsChanged(d), false);
});

test('QA-03: an intended edit changes its own field and keeps the rest', () => {
  const d = draftFromListing(listing());
  const edits = [
    [{ ratePct: 13.5 }, { rate_bps: 1350 }],
    [{ capTaka: 0 }, { cap_paisa_per_order: null }],
    [{ bonusTaka: 30 }, { new_customer_bonus_paisa: 3000 }],
    [{ discountPct: 10.5 }, { customer_discount_bps: 1050 }],
    [{ samples: false }, { samples_allowed: false }],
    [{ tierPct: 16 }, { tiers: [{ min_delivered_in_month: 10, rate_bps: 1600 }, TERMS.tiers[1]] }],
    [{ moreTiers: [{ after: 30, pct: 17.75 }] }, { tiers: [TERMS.tiers[0], { min_delivered_in_month: 30, rate_bps: 1775 }] }],
    [{ basis: 'FIXED', fixedTaka: 65 }, { basis: 'FIXED', rate_bps: null, fixed_paisa_per_unit: 6500, tiers: [] }],
  ];
  for (const [edit, change] of edits) {
    const next = reopen({ ...d, ...edit });
    assert.deepEqual(termsPayload(next), { ...TERMS, ...change });
    assert.equal(termsChanged(next), true);
  }
});

test('QA-03: a kept draft gives its edits, not old copies of what changed elsewhere', () => {
  const kept = { ...draftFromListing(listing()), ratePct: 14 };
  const changed = listing({ terms: { ...TERMS, cap_paisa_per_order: 30_000 }, deal_mode: 'OPEN' });
  const d = reopen(kept, changed);
  assert.deepEqual(termsPayload(d), { ...TERMS, cap_paisa_per_order: 30_000, rate_bps: 1400 });
  assert.equal(d.join, 'OPEN');
  // A draft from before this fix has one tier and no starting point; the second tier stays.
  const { origin: _origin, baseTerms: _base, moreTiers: _more, ...old } = draftFromListing(listing());
  assert.deepEqual(termsPayload(reopen(old)), TERMS);
  assert.deepEqual(termsPayload(resumeEdit('{broken', listing())), TERMS);
  assert.deepEqual(termsPayload(resumeEdit(JSON.stringify({ ...kept, listingId: 'other' }), listing())), TERMS);
});

test('QA-03: a new listing keeps what the wizard does not show of the terms it was made with', () => {
  const made = { ...TERMS, tiers: [], cap_paisa_per_order: null, new_customer_bonus_paisa: 0 };
  const d = { ...emptyDraft(), ratePct: 12.5, discountPct: 5.5, samples: true, listingId: 'l1', baseTerms: made };
  assert.deepEqual(termsPayload(d), made);
  assert.deepEqual(termsPayload({ ...d, ratePct: 20 }), { ...made, rate_bps: 2000 });
  // The shop's deal defaults arrive whole, not rounded to 13%.
  assert.equal(termsFields(TERMS).ratePct, 12.5);
  assert.deepEqual(termsFields(TERMS).moreTiers, [{ after: 20, pct: 17.75 }]);
  assert.deepEqual(['12.5', '12.34', '10'], [12.5, 12.34, 10].map(pctText));
});

test('QA-03: the end date is the day in Bangladesh, and what cannot be edited is named', () => {
  assert.equal(draftFromListing(listing()).endsAt, '2027-01-11');
  assert.deepEqual(keptParts(TERMS), ['scope', 'window', 'hold', 'dates', 'districts']);
  assert.deepEqual(keptParts({ basis: 'PERCENT', rate_bps: 1000, attribution_window_days: 7, eligibility: { min_level: 1, districts: null } }), []);
});

// ------------------------------------------------------------------ QA-04 ---

const say = (table) => (key, values = {}) => table[key].replace(/\{(\w+)\}/g, (_, name) => String(values[name]));
const effect = {
  change: 'REDUCTION',
  worse: ['commission'],
  better: [],
  same: false,
  notice_days: 14,
  effective_at: '2026-12-24T18:30:00Z',
  creators_now: 0,
  creators_waiting: 2,
  creators_private: 0,
};

test('QA-04: the seller reads the reason, the notice and the day the server gave', () => {
  assert.deepEqual(effectLines(effect, 'en', say(listingsEn)), [
    'This is worse for creators: what one order pays.',
    // Half past midnight in Dhaka: the 25th there, still the 24th in UTC.
    'Creators on the old terms: 2. We tell them now, with 14 days of notice. The new terms apply to them from 25 December 2026, or as soon as they accept.',
  ]);
  const bn = effectLines(effect, 'bn', say(listingsBn)).join(' ');
  assert.match(bn, /প্রতি অর্ডারের আয়/);
  assert.match(bn, /২৫ ডিসেম্বর/);
  assert.match(bn, /১৪ দিনের নোটিশ/);
});

test('QA-04: mixed, immediate, better, unchanged and negotiated each say what happens', () => {
  const lines = (over) => effectLines({ ...effect, ...over }, 'en', say(listingsEn)).join(' ');
  const mixed = lines({ worse: ['window', 'bonus'], better: ['commission'] });
  assert.match(mixed, /worse for creators: how many days a click counts, the bonus for a new customer\./);
  assert.match(mixed, /also better in one way.*what one order pays/);
  const now = lines({ notice_days: 0, effective_at: null, creators_now: 2, creators_waiting: 0 });
  assert.match(now, /applies at once to the creators on this deal: 2/);
  assert.doesNotMatch(now, /days of notice/);
  assert.match(lines({ change: 'IMPROVEMENT', worse: [], better: ['cap'], effective_at: null, creators_now: 1, creators_waiting: 0 }), /better for creators: the cap per order/);
  assert.match(lines({ change: 'NEUTRAL', worse: [], effective_at: null, creators_now: 1, creators_waiting: 0 }), /does not change what creators earn/);
  assert.equal(lines({ same: true }), 'The deal terms are the same as now. Saving does not change them for anyone.');
  const own = lines({ effective_at: null, creators_waiting: 0, creators_private: 1 });
  assert.match(own, /stay as they are: 1\./);
  assert.match(own, /No creator on this deal is on these terms/);
});

// ------------------------------------------------------------------ QA-07 ---

test('QA-07: no step after a gap can be reached, whichever step is asked for', () => {
  const missing = emptyDraft();
  assert.equal(firstProblem(missing, 1), null); // Next from step 1
  for (const target of [3, 4, 5, 6, 7]) assert.deepEqual(firstProblem(missing, target - 1), { step: 2, key: 'ls.err.product' });
  const picked = { ...missing, productId: 'p1', productName: 'Kurti', productPricePaisa: 245_000 };
  assert.equal(firstProblem(picked), null);
  // A product without a price would publish a ৳0 deal.
  assert.deepEqual(stepProblem({ ...picked, productPricePaisa: 0 }, 2), { step: 2, key: 'ls.err.noPrice' });
  assert.deepEqual(firstProblem({ ...picked, destination: 'WEBSITE' }), { step: 5, key: 'ls.err.url' });
  assert.equal(firstProblem({ ...picked, destination: 'WEBSITE' }, 4), null);
});

test('QA-07: a higher rate that would be left out is said, not dropped', () => {
  const ok = { ...emptyDraft(), productId: 'p1', productPricePaisa: 245_000, tierAfter: 10, tierPct: 15 };
  assert.equal(stepProblem(ok, 3), null);
  for (const wrong of [{ tierPct: 0 }, { tierAfter: 0 }, { tierPct: 10 }, { moreTiers: [{ after: 5, pct: 20 }] }, { moreTiers: [{ after: 20, pct: 15 }] }]) {
    assert.deepEqual(stepProblem({ ...ok, ...wrong }, 3), { step: 3, key: 'ls.err.tiers' });
  }
});
