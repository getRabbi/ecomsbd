import assert from 'node:assert/strict';
import { test } from 'node:test';

import { goTarget } from '../lib/market-link.ts';

/** Listings (L-1 B6, L-2 … L-3): `/go` for WEBSITE deals, then the wizard and pages. */

const ok = (data) => ({ ok: true, status: 200, data });

test('B6: /go sends a WEBSITE deal to the shop page, only over https', () => {
  const page = 'https://noorfashion.com.bd/products/panjabi?x=1';
  assert.equal(goTarget(ok({ kind: 'REDIRECT', url: page, handle: 'rima', promo_code: 'RIMA10' })), page);
  assert.equal(
    goTarget(ok({ kind: 'REDIRECT', url: 'https://www.facebook.com/noor/posts/123', handle: null, promo_code: null })),
    'https://www.facebook.com/noor/posts/123',
  );
  for (const url of ['http://noor.com/x', 'javascript:alert(1)', 'https://', '//evil.com/x', 'https://evil com/x']) {
    assert.equal(goTarget(ok({ kind: 'REDIRECT', url, handle: null, promo_code: null })), '/deals', url);
  }
  // A fallback never leaves ecomsbd.com, even with an https url.
  assert.equal(goTarget(ok({ kind: 'FALLBACK', url: page, handle: null, promo_code: 'X' })), '/deals');
  assert.equal(goTarget(ok({ kind: 'REDIRECT', url: 'https://wa.me/8801700000001', handle: null, promo_code: null })), 'https://wa.me/8801700000001');
});

// ------------------------------------------------------------------ L-2 ---

import { readFileSync, existsSync } from 'node:fs';

import {
  bestWindow,
  briefPayload,
  buyerPricePaisa,
  conversion,
  draftFromListing,
  earnFromTerms,
  earnPerOrderPaisa,
  editEffect,
  emptyDraft,
  firstProblem,
  listingPatch,
  listingsBn,
  listingsEn,
  readDraft,
  takaToPaisa,
  termsPayload,
} from '../lib/listings.ts';
import { SHELL_ROUTES, shellRewrites } from '../shell-routes.mjs';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');

test('L12: every listings string has English and Bangla', () => {
  assert.deepEqual(Object.keys(listingsBn).sort(), Object.keys(listingsEn).sort());
  for (const [key, value] of Object.entries(listingsBn)) assert.ok(value.trim(), key);
});

test('L3: creators earn the rate of the discounted price; fixed and cap in taka', () => {
  const d = { ...emptyDraft(), ratePct: 12, discountPct: 10 };
  assert.equal(buyerPricePaisa(245_000, 10), 220_500);
  assert.equal(earnPerOrderPaisa(d, 245_000), 26_460);
  assert.equal(earnPerOrderPaisa({ ...d, basis: 'FIXED', fixedTaka: 150 }, 245_000), 15_000);
  assert.equal(earnPerOrderPaisa({ ...d, capTaka: 200 }, 245_000), 20_000);
  assert.equal(earnFromTerms({ basis: 'PERCENT', rate_bps: 1200, customer_discount_bps: 1000 }, 245_000), 26_460);
  assert.equal(takaToPaisa('2,450'), 245_000);
  assert.equal(takaToPaisa('২৪৫০'), 245_000);
  assert.equal(takaToPaisa('abc'), 0);
});

test('L3–L6: the draft becomes the API payloads', () => {
  const d = {
    ...emptyDraft(),
    ratePct: 12,
    discountPct: 10,
    samples: true,
    bonusTaka: 50,
    tierAfter: 20,
    tierPct: 15,
    join: 'APPROVAL',
    niches: ['womens-fashion'],
    platforms: ['FACEBOOK'],
    minFollowers: 5000,
    minLevel: 2,
    maxCreators: 20,
    destination: 'WEBSITE',
    destinationUrl: ' https://facebook.com/sita/posts/1 ',
    points: ['Soft cotton', '', 'COD everywhere'],
    hashtags: '#EidKurti, sitafashion',
  };
  assert.deepEqual(termsPayload(d), {
    basis: 'PERCENT',
    rate_bps: 1200,
    customer_discount_bps: 1000,
    samples_allowed: true,
    new_customer_bonus_paisa: 5000,
    tiers: [{ min_delivered_in_month: 20, rate_bps: 1500 }],
  });
  const patch = listingPatch(d);
  assert.equal(patch.deal_mode, 'APPROVAL');
  assert.deepEqual(patch.auto_approve, { niches: ['womens-fashion'], platforms: ['FACEBOOK'], min_followers: 5000, min_level: 2 });
  assert.equal(patch.destination_url, 'https://facebook.com/sita/posts/1');
  assert.deepEqual(patch.brief, { points: ['Soft cotton', 'COD everywhere'], do: null, dont: null, hashtags: ['#EidKurti', '#sitafashion'] });
  assert.equal(briefPayload(emptyDraft()), null);
  assert.equal(listingPatch(emptyDraft()).destination_url, null);
});

test('L7: publishing checks every step and sends the seller back to the first gap', () => {
  assert.deepEqual(firstProblem(emptyDraft()), { step: 2, key: 'ls.err.product' });
  const ready = { ...emptyDraft(), productId: 'p1' };
  assert.equal(firstProblem(ready), null);
  assert.equal(firstProblem({ ...ready, goal: 'content' }).step, 1);
  assert.equal(firstProblem({ ...ready, destination: 'WEBSITE', destinationUrl: 'http://x.com' }).step, 5);
  assert.equal(firstProblem({ ...ready, productMode: 'new', newName: 'Kurti', newPrice: '2450' }).key, 'ls.err.category');
  // Autosave round trip; a broken or foreign value is ignored.
  assert.deepEqual(readDraft(JSON.stringify({ ...ready, step: 9 })).step, 7);
  assert.equal(readDraft('{bad'), null);
  assert.equal(readDraft(JSON.stringify({ v: 2 })), null);
});

test('L11: an edit says whether creators get it at once or after notice', () => {
  assert.equal(editEffect(20_000, 26_000), 'better');
  assert.equal(editEffect(26_000, 20_000), 'lower');
  const d = draftFromListing({
    id: 'l1',
    product_id: 'p1',
    title_en: 'Kurti',
    display_price_paisa: 245_000,
    status: 'ACTIVE',
    deal_mode: 'OPEN',
    terms: { basis: 'PERCENT', rate_bps: 1200, customer_discount_bps: 1000, samples_allowed: true },
    auto_approve: { niches: ['kids'] },
    destination: 'FORM',
    brief: { points: ['a', 'b'], do: 'x', dont: null, hashtags: ['#a'] },
  });
  assert.equal(d.listingId, 'l1');
  assert.equal(d.ratePct, 12);
  assert.equal(d.discountPct, 10);
  assert.deepEqual(d.points, ['a', 'b', '']);
  assert.equal(d.step, 3);
});

test('L8: KPIs and the best posting time come from real counts only', () => {
  assert.equal(conversion(31, 1240), '2.5%');
  assert.equal(conversion(3, 0), null);
  const hours = Array(24).fill(0);
  hours[19] = 4;
  hours[20] = 3;
  assert.equal(bestWindow(hours, 4), null);
  assert.deepEqual(bestWindow(hours, 7), { from: 17, to: 21 });
});

test('L-2: /creators/deals/new stays static; ids go to the listing shell', () => {
  assert.ok(SHELL_ROUTES.some((r) => r.prefix === '/creators/deals' && r.param === 'id'));
  assert.ok(shellRewrites().some((r) => r.source === '/creators/deals/:id' && r.destination === '/creators/deals/_shell'));
  // Static siblings win over afterFiles rewrites: the wizard page is a real file.
  assert.ok(existsSync(new URL('../app/(app)/(seller)/creators/deals/new/page.tsx', import.meta.url)));
  assert.match(read('../app/(app)/(seller)/creators/deals/[id]/layout.tsx'), /shellParams\('id'\)/);
  assert.match(read('../next.config.ts'), /afterFiles/);
  assert.match(read('../app/(app)/(seller)/creators/deals/new/page.tsx'), /<ListingWizard/);
});

test('L1: "Post a listing" in the Deals header, on Home and in ⌘K; deal cards open the listing page', () => {
  const deals = read('../app/(app)/(seller)/creators/deals/page.tsx');
  assert.match(deals, /href="\/creators\/deals\/new" data-testid="post-listing"/);
  assert.match(deals, /href=\{`\/creators\/deals\/\$\{item\.id\}`\}/);
  assert.match(read('../app/(app)/(seller)/home/page.tsx'), /href="\/creators\/deals\/new"[^>]*>\s*\{t\('sh\.postDeal'\)\}/);
  assert.match(read('../lib/palette.ts'), /'pal\.net\.postDeal': 'Post a listing'/);
  assert.match(read('../lib/network-strings.ts'), /'sh\.postDeal': 'Post a listing'/);
  assert.match(read('../components/CommandPalette.tsx'), /`\/creators\/deals\/\$\{item\.id\}`/);
});

test('L5/L7 + D7: the wizard never calls the market API before verification', () => {
  const wizard = read('../components/listings/ListingWizard.tsx');
  assert.match(wizard, /const verified = featureOpen\(me, 'deals'\)/);
  assert.match(wizard, /useApi<MarketSettings>\(verified \? '\/market\/settings' : null\)/);
  assert.match(wizard, /if \(!verified\) \{\s*\/\/[^\n]*\n\s*setDone\('draft'\)/);
  assert.match(wizard, /'\/market\/listings\/with-product'/);
  assert.match(wizard, /<VerificationCard \/>/);
});

// ------------------------------------------------------------------ L-3 ---

import { cardDiscountPct, cardEarnPaisa, filterDeals, NO_DEAL_FILTERS } from '../lib/listings.ts';

test('L10: cards earn from the terms; niche, earning and discount filters', () => {
  const a = { category: 'womens-fashion', display_price_paisa: 245_000, per_delivered_paisa: 1, commission: { basis: 'PERCENT', rate_bps: 1200, customer_discount_bps: 1000 } };
  const b = { category: 'kids', display_price_paisa: 50_000, per_delivered_paisa: 5000, commission: null };
  assert.equal(cardEarnPaisa(a), 26_460);
  assert.equal(cardEarnPaisa(b), 5000);
  assert.equal(cardDiscountPct(a), 10);
  assert.deepEqual(filterDeals([a, b], NO_DEAL_FILTERS), [a, b]);
  assert.deepEqual(filterDeals([a, b], { ...NO_DEAL_FILTERS, niche: 'kids' }), [b]);
  assert.deepEqual(filterDeals([a, b], { ...NO_DEAL_FILTERS, minEarnPaisa: 20_000 }), [a]);
  assert.deepEqual(filterDeals([a, b], { ...NO_DEAL_FILTERS, discountOnly: true }), [a]);
  const feed = read('../components/market/StudioFeed.tsx');
  assert.match(feed, /t\('ld\.cardEarn'/);
  assert.match(feed, /creators_earning_band/);
  assert.match(feed, /className="dealfilters"/);
});

test('L9/L10: new shops filter; the shop rating on cards and the deal page; the dark button keeps its fill', () => {
  const fresh = { category: 'kids', display_price_paisa: 50_000, per_delivered_paisa: 5000, shop_new: true };
  const old = { category: 'kids', display_price_paisa: 50_000, per_delivered_paisa: 5000, shop_new: false };
  const unknown = { category: 'kids', display_price_paisa: 50_000, per_delivered_paisa: 5000 };
  assert.deepEqual(filterDeals([fresh, old, unknown], { ...NO_DEAL_FILTERS, newShopsOnly: true }), [fresh]);
  assert.deepEqual(filterDeals([fresh, old, unknown], NO_DEAL_FILTERS), [fresh, old, unknown]);
  const feed = read('../components/market/StudioFeed.tsx');
  assert.match(feed, /newShopsOnly/);
  assert.match(feed, /t\('ld\.shopRating'/);
  assert.match(feed, /t\('ld\.newShop'\)/);
  const page = read('../app/(app)/(studio)/studio/deals/[slug]/page.tsx');
  assert.match(page, /data-testid="deal-rating"/);
  assert.match(page, /shop_rating/);
  // Glass restyles .btn after .btn--dark: the last .btn--dark rule must set the fill again.
  const css = read('../app/globals.css');
  const last = css.slice(css.lastIndexOf('.btn--dark {'));
  assert.match(last.slice(0, last.indexOf('}')), /background: #000/);
});

test('L9: the deal page earns from the terms, labels the estimate, checks qualify, takes or applies', () => {
  const page = read('../app/(app)/(studio)/studio/deals/[slug]/page.tsx');
  assert.match(page, /earnFromTerms\(terms, d\.display_price_paisa\)/);
  assert.match(page, /t\('ld\.lineDelivered'\)/);
  assert.match(page, /t\('ld\.lineHold', \{ days: n\(s\?\.hold_days \?\? 10\) \}\)/);
  assert.match(page, /earnPaisa \* perWeek \* 4/);
  assert.match(page, /<Chip label=\{t\('ld\.estimateMark'\)\} \/>/);
  assert.match(page, /data-testid="deal-qualify"/);
  assert.match(page, /t\('ld\.take'\)/);
  assert.match(page, /t\('ld\.pitch'\)/);
  assert.match(page, /t\('ld\.sample'\)/);
  assert.match(page, /<DealShare contract=\{current\} \/>/);
  assert.match(page, /<ContractCard contract=\{current\} side="CREATOR"/);
  // Every estimate is labelled (L12): the calculator line says so in both languages.
  assert.match(listingsEn['ld.calcMonth'], /estimate/);
  assert.match(listingsBn['ld.calcMonth'], /আনুমানিক/);
});
