import assert from 'node:assert/strict';
import { test } from 'node:test';

import { listingPreviews, listingsBn, listingsEn } from '../lib/listings.ts';
import { compareFormat, compareFormats, comparePrice, compareRows, hasPublicPage } from '../lib/market-v2.ts';
import { isBuyerPreview } from '../lib/order-form.ts';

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
  assert.equal(compareFormat(cards, 'DEDICATED_VIDEO'), 'DEDICATED_VIDEO');
  assert.deepEqual(price(cards, 'DEDICATED_VIDEO'), { key: 'price', values: [null, null], best: [false, false] });
  assert.deepEqual(cards.map((c) => comparePrice(c, 'DEDICATED_VIDEO').kind), ['NONE', 'NONE']);
});

test('QA-09: one who offers it is not "best"; two are compared by the price with the fee', () => {
  assert.deepEqual(price([reel('a', 2000), both('b', 5000)], 'DEDICATED_VIDEO'), { key: 'price', values: [null, 550_000], best: [false, false] });
  const two = [both('a', 6000), both('b', 5000)];
  assert.deepEqual(price(two, 'DEDICATED_VIDEO'), { key: 'price', values: [660_000, 550_000], best: [false, true] });
  assert.deepEqual(comparePrice(two[1], 'DEDICATED_VIDEO'), { kind: 'TOTAL', paisa: 550_000, packageId: 'b-full' });
});

test('QA-09: ৳0 is a price; a rate by views is neither missing nor a total', () => {
  assert.deepEqual(price([both('a', 0), both('b', 5000)], 'DEDICATED_VIDEO'), { key: 'price', values: [0, 550_000], best: [true, false] });
  const views = card('v', [{ ...flat('v-1', 'DEDICATED_VIDEO', 0), terms: { model: 'CPM', rate_per_1000_paisa: 5000, cap_paisa: 300_000 } }]);
  const found = comparePrice(views, 'DEDICATED_VIDEO');
  assert.equal(found.kind, 'RATE');
  assert.deepEqual([found.price.basis, found.price.paisa, found.packageId], ['VIEWS', 5000, 'v-1']);
  assert.deepEqual(price([views, both('b', 5000)], 'DEDICATED_VIDEO').best, [false, false]);
  assert.equal(comparePrice({ handle: 'old', stats: [] }, 'SHORT_VIDEO').kind, 'NONE');
});

test('QA-09: another format can be chosen: the usual four and what these creators offer, once each', () => {
  const cards = [reel('a', 1), card('b', [flat('b-g', 'GIVEAWAY', 1)])];
  assert.deepEqual(compareFormats(cards, 'PHOTO_POST'), ['SHORT_VIDEO', 'DEDICATED_VIDEO', 'STORY_SET', 'LIVE_SELLING', 'GIVEAWAY', 'PHOTO_POST']);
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
