import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { emptyDraft, firstProblem, listingPatch, readDraft, termsPayload } from '../lib/listings.ts';
import { rateAdvice, sayPoints, sayText } from '../lib/seller-post.ts';

/** Seller app final, S5: posting a product on one page (D14, D15). */
const form = ['ListingWizard', 'ProductPart', 'MoreOptions', 'OrderMoney', 'VideoField'].map((name) => readFileSync(new URL(`../components/listings/${name}.tsx`, import.meta.url), 'utf8')).join('\n');

test('the page sends the same body as the seven steps did', () => {
  const d = { ...emptyDraft(), productId: 'p1', productName: 'Bag', productPricePaisa: 180_000, ratePct: 12, samples: true, points: sayPoints('Real leather\nLong strap') };
  assert.equal(firstProblem(d), null);
  assert.deepEqual(termsPayload(d), { basis: 'PERCENT', customer_discount_bps: 0, samples_allowed: true, rate_bps: 1200 });
  assert.deepEqual(listingPatch(d), {
    deal_mode: 'OPEN',
    auto_approve: { niches: [], platforms: [], min_followers: 0 },
    max_creators: null,
    ends_at: null,
    destination: 'FORM',
    destination_url: null,
    brief: { points: ['Real leather', 'Long strap'], do: null, dont: null, hashtags: [] },
  });
});

test('a draft survives a reload', () => {
  const d = { ...emptyDraft(), productId: 'p1', ratePct: 15, points: ['a', 'b', ''], endsAt: '2027-02-01' };
  assert.deepEqual(readDraft(JSON.stringify(d)), d);
});

test('nothing the seven steps asked is lost', () => {
  for (const field of ['productId', 'newName', 'newPrice', 'newCategory', 'newDescEn', 'newDescBn', 'newStock', 'basis', 'ratePct', 'fixedTaka', 'discountPct', 'samples', 'bonusTaka', 'capTaka', 'tierAfter', 'tierPct', 'moreTiers', 'join', 'niches', 'platforms', 'minFollowers', 'minLevel', 'maxCreators', 'endsAt', 'destination', 'destinationUrl', 'points', 'doText', 'dontText', 'hashtags']) {
    assert.ok(new RegExp(`set\\([^;]*\\b${field}\\b`).test(form), field);
  }
});

test('one text box is up to three points of 200 letters, and no word is cut', () => {
  assert.deepEqual(sayPoints(''), ['', '', '']);
  assert.deepEqual(sayPoints('one\n\n two \n'), ['one', 'two', '']);
  const long = `${'word '.repeat(60)}end`;
  const points = sayPoints(long);
  assert.ok(points.every((point) => point.length <= 200));
  assert.equal(points.join(' ').trim(), long);
  assert.equal(sayPoints('a\nb\nc\nd')[2], 'c d');
  assert.equal(sayText(['one', '', 'two']), 'one\ntwo');
});

test('D15: the hint needs enough products', () => {
  const usual = { category: 'bags', products: 40, low_bps: 1000, high_bps: 1500 };
  assert.equal(rateAdvice(8, usual).tone, 'low');
  assert.deepEqual(rateAdvice(10, usual), { tone: 'good', low: 10, high: 15 });
  assert.equal(rateAdvice(16, usual).tone, 'high');
  assert.equal(rateAdvice(12, { ...usual, products: null, low_bps: null, high_bps: null }), null);
  assert.equal(rateAdvice(12, null), null);
});
