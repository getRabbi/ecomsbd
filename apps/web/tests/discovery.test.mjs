import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  BATCH_SIZE,
  dealHref,
  discoveryBn,
  discoveryEn,
  dwellBucket,
  EventBatch,
  eventId,
  FEED_SURFACES,
  feedPositionFrom,
  HIDE_REASONS,
  ImpressionLedger,
  queryHash,
  VISIBLE_MS,
  VISIBLE_RATIO,
} from '../lib/discovery.ts';

/**
 * V5 Phase M5 in the workstation: the discovery feed's strings, impression
 * rules (≥ 50% visible for ≥ 1 s, once per response), event batching, search
 * privacy (only a hash leaves the browser) and the feed position carried from
 * a card to the deal page and back on take / apply.
 */

test('every discovery string has English and Bangla, every tab and hide reason too', () => {
  assert.deepEqual(Object.keys(discoveryBn).sort(), Object.keys(discoveryEn).sort());
  for (const [key, value] of Object.entries(discoveryBn)) assert.ok(value.trim(), key);
  for (const surface of FEED_SURFACES) {
    assert.ok(discoveryEn[`disc.tab.${surface}`], surface);
    assert.ok(discoveryEn[`disc.empty.${surface}`], surface);
  }
  for (const reason of HIDE_REASONS) assert.ok(discoveryEn[`disc.hide.${reason}`], reason);
  assert.deepEqual([...HIDE_REASONS].sort(), ['ALREADY_PROMOTED', 'COMMISSION_LOW', 'NOT_MY_NICHE', 'SELLER_TRUST']);
});

test('an impression is half visible for a second, counted once per response', () => {
  assert.equal(VISIBLE_RATIO, 0.5);
  assert.equal(VISIBLE_MS, 1000);
  const ledger = new ImpressionLedger();
  assert.equal(ledger.seen('r1', 'l1'), true);
  assert.equal(ledger.seen('r1', 'l1'), false);
  assert.equal(ledger.seen('r2', 'l1'), true); // a new feed response counts again
});

test('events leave in batches of 20 or on drain', () => {
  const batch = new EventBatch();
  for (let i = 0; i < BATCH_SIZE - 1; i += 1) {
    assert.equal(batch.add({ type: 'impression', id: `e${i}` }), null);
  }
  const full = batch.add({ type: 'impression', id: 'last' });
  assert.equal(full?.length, BATCH_SIZE);
  assert.equal(batch.size, 0);
  batch.add({ type: 'open', id: 'o' });
  assert.deepEqual(batch.drain().map((e) => e.id), ['o']);
  assert.deepEqual(batch.drain(), []);
});

test('event ids are unique enough and short', () => {
  const ids = new Set(Array.from({ length: 200 }, () => eventId()));
  assert.equal(ids.size, 200);
  for (const id of ids) assert.ok(id.length <= 64 && /^[a-z0-9-]+$/.test(id));
});

test('dwell buckets match the API', () => {
  assert.equal(dwellBucket(500), '0-2');
  assert.equal(dwellBucket(3_000), '2-5');
  assert.equal(dwellBucket(10_000), '5-15');
  assert.equal(dwellBucket(30_000), '15-60');
  assert.equal(dwellBucket(120_000), '60+');
});

test('a search leaves the browser as a hash only', () => {
  const hash = queryHash('  Panjabi ');
  assert.match(hash, /^[0-9a-f]{8}$/);
  assert.equal(hash, queryHash('panjabi'));
  assert.notEqual(hash, queryHash('saree'));
  assert.match(queryHash('পাঞ্জাবি'), /^[0-9a-f]{8}$/);
  const feed = readFileSync(new URL('../components/market/StudioFeed.tsx', import.meta.url), 'utf8');
  assert.match(feed, /query_hash: queryHash\(text\)/);
});

test('the feed position travels to the deal page and back, malformed values dropped', () => {
  const where = { surface: 'for_you', request_id: 'abc123', position: 4 };
  const href = dealHref('cotton-panjabi', where);
  assert.equal(href, '/studio/deals/cotton-panjabi?s=for_you&rid=abc123&pos=4');
  const params = new URL(href, 'https://app.ecomsbd.com').searchParams;
  assert.deepEqual(feedPositionFrom(params), where);
  assert.equal(dealHref('x', null), '/studio/deals/x');
  assert.equal(feedPositionFrom(new URLSearchParams('s=for_you&rid=a&pos=0')), null);
  assert.equal(feedPositionFrom(new URLSearchParams('s=DROP TABLE&rid=a&pos=1')), null);
  assert.equal(feedPositionFrom(new URLSearchParams('rid=a&pos=1')), null);
  const page = readFileSync(new URL('../app/(app)/(studio)/studio/deals/[slug]/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /\/take`, where \?\? undefined\)/);
  assert.match(page, /\.\.\.\(where \?\? \{\}\)/);
});
