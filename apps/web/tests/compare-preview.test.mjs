import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { listingPreviews, listingsBn, listingsEn } from '../lib/listings.ts';
import { compareFacts, compareRows, hasPublicPage, RECORD } from '../lib/market-v2.ts';
import { isBuyerPreview } from '../lib/order-form.ts';
import { sellerEn } from '../lib/seller-strings.ts';

// ------------------------------------------------------------------ QA-09 ---

const flat = (id, format, taka) => ({ id, format, platform: 'facebook', title: null, terms: { model: 'FLAT', price_paisa: taka * 100 }, delivery_days: 3, revisions: 1, extras: {} });
/** The API's own shape: `total_paisa` has this shop's fee in it. */
const card = (handle, packages) => ({
  handle,
  stats: [],
  packages,
  deals: Object.fromEntries(
    packages.filter((p) => p.terms.model === 'FLAT').map((p) => [p.format, { price_paisa: p.terms.price_paisa, total_paisa: Math.round(p.terms.price_paisa * 1.1), per_1000_views_paisa: null }]),
  ),
});
const price = (cards, format) => compareRows(cards, format).find((row) => row.key === 'price');
const reel = (handle, taka) => card(handle, [flat(`${handle}-reel`, 'SHORT_VIDEO', taka)]);
const both = (handle, taka) => card(handle, [flat(`${handle}-reel`, 'SHORT_VIDEO', 1000), flat(`${handle}-full`, 'DEDICATED_VIDEO', taka)]);

test('QA-09: a format nobody offers keeps its name and its price row, with no best', () => {
  const cards = [reel('a', 2000), reel('b', 3000)];
  assert.deepEqual(price(cards, 'DEDICATED_VIDEO'), { key: 'price', values: [null, null], best: [false, false] });
});

test('creators without finished work are compared by what they show, and nothing is made up', () => {
  const stat = { platform: 'tiktok', title: null, handle: 'a', url: '', followers: 12_000, source: 'L2', median_views: null, engagement_bps: null, read_at: null };
  const fresh = { ...card('a', []), niches: ['fashion', 'beauty', 'food'], stats: [stat], videos: 4, hire_open: false, rate_from_paisa: 90_000, availability: { status: 'OPEN', until: null }, rating_avg: null, reviews: 0 };
  assert.deepEqual(compareFacts(fresh), { platform: 'TikTok', followers: 12_000, checked: true, topics: ['fashion', 'beauty'], videos: 4, from: null, availability: { status: 'OPEN', until: null } });
  // A price only of somebody who can be hired; a number they typed is not "checked".
  const typed = compareFacts({ ...fresh, hire_open: true, stats: [{ ...stat, source: 'L0' }] });
  assert.deepEqual([typed.from, typed.checked], [90_000, false]);
  // An older API, a creator without a channel: unknown stays unknown.
  assert.deepEqual(compareFacts({ ...card('b', []), rate_from_paisa: null }), { platform: '', followers: null, checked: false, topics: [], videos: null, from: null, availability: null });
  const rows = compareRows([fresh, { ...fresh, handle: 'c' }], 'sell').map((row) => row.key);
  assert.ok(!RECORD.some((key) => rows.includes(key)));
});

test('QA-09: one who offers it is not "best"; two are compared by the price with the fee', () => {
  assert.deepEqual(price([reel('a', 2000), both('b', 5000)], 'DEDICATED_VIDEO'), { key: 'price', values: [null, 550_000], best: [false, false] });
  const two = [both('a', 6000), both('b', 5000)];
  assert.deepEqual(price(two, 'DEDICATED_VIDEO'), { key: 'price', values: [660_000, 550_000], best: [false, true] });
});

test('QA-09: ৳0 is a price; a rate by views is neither missing nor a total', () => {
  assert.deepEqual(price([both('a', 0), both('b', 5000)], 'DEDICATED_VIDEO'), { key: 'price', values: [0, 550_000], best: [true, false] });
  const views = card('v', [{ ...flat('v-1', 'DEDICATED_VIDEO', 0), terms: { model: 'CPM', rate_per_1000_paisa: 5000, cap_paisa: 300_000 } }]);
  assert.deepEqual(price([views, both('b', 5000)], 'DEDICATED_VIDEO'), { key: 'price', values: [null, 550_000], best: [false, false] });
  // The table says where that price is; "no price" would be wrong.
  assert.equal(sellerEn['s.find.askPrice'], 'Price on their page');
  assert.match(readFileSync(new URL('../components/seller/creators/CompareBox.tsx', import.meta.url), 'utf8'), /'s\.find\.askPrice'/);
});

// ------------------------------------------------------------------ QA-08 ---

const SITE = 'https://site.test';
const listing = (destination, rest = {}) => ({ slug: 'panjabi-1', destination, ...rest });

test('QA-08: an order-form deal has a creator page and a buyer page, in the reader’s language', () => {
  assert.deepEqual(listingPreviews(listing('FORM'), SITE, 'en'), [
    { kind: 'Creator', href: `${SITE}/deals/panjabi-1` },
    { kind: 'Buyer', href: `${SITE}/o/panjabi-1?view=preview` },
  ]);
  assert.deepEqual(listingPreviews(listing('FORM'), SITE, 'bn').map((p) => p.href), [`${SITE}/bn/deals/panjabi-1`, `${SITE}/bn/o/panjabi-1?view=preview`]);
});

test('QA-08: a test shop’s one-hour key goes to both pages, and no link carries a creator’s code', () => {
  const [creator, buyer] = listingPreviews(listing('FORM', { preview: '17.ab+c' }), SITE, 'en').map((p) => new URL(p.href));
  assert.equal(creator.searchParams.get('preview'), '17.ab+c');
  assert.equal(buyer.searchParams.get('preview'), '17.ab+c');
  assert.equal(isBuyerPreview(creator.searchParams), false);
  assert.equal(isBuyerPreview(buyer.searchParams), true);
  for (const url of [creator, buyer]) assert.equal(url.searchParams.has('r'), false);
});

test('QA-08: a shopper’s link, and a test shop’s, still order for real', () => {
  for (const query of ['', 'r=AB12CD', 'r=AB12CD&preview=17.abc']) assert.equal(isBuyerPreview(new URLSearchParams(query)), false, query);
  assert.equal(isBuyerPreview(null), false);
});

test('QA-08: elsewhere the link says where buyers really order', () => {
  const site = listingPreviews(listing('WEBSITE', { destination_url: 'https://shop.test/p' }), SITE, 'en');
  assert.deepEqual(site.map((p) => [p.kind, p.href]), [['Creator', `${SITE}/deals/panjabi-1`], ['Website', 'https://shop.test/p']]);
  assert.deepEqual(listingPreviews(listing('WEBSITE', { destination_url: 'javascript:alert(1)' }), SITE, 'en').map((p) => p.kind), ['Creator']);
  for (const chat of ['MESSENGER', 'WHATSAPP']) assert.deepEqual(listingPreviews(listing(chat), SITE, 'en')[1], { kind: chat, href: null });
  for (const kind of ['Creator', 'Buyer', 'Website', 'MESSENGER', 'WHATSAPP']) {
    for (const table of [listingsEn, listingsBn]) assert.ok(table[`lp.page${kind}.hint`], kind);
  }
});

// ------------------------------------------------------------------ QA-11 ---

test('QA-11: only the API’s own word closes the public page', () => {
  assert.equal(hasPublicPage({ public_page: false, handle: 'rimi' }), false);
  for (const profile of [{ public_page: true }, { handle: 'test_creator' }, null, undefined]) assert.equal(hasPublicPage(profile), true);
});
