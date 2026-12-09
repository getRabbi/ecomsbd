import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { CHANNEL_TABS, channelWords } from '../lib/channel.ts';
import { HIRE_REVIEW_TAGS, hireReviewBn, hireReviewEn, reviewLine } from '../lib/hire-review.ts';
import { MAX_TAGS, toggleTag, trustBn, trustEn } from '../lib/market-trust.ts';

/** V6 WP-H6.1: reviews of hires on the web. */

const trust = readFileSync(new URL('../../../backend/app/reviews/trust.py', import.meta.url), 'utf8');

test('every string has English and Bangla; every hire tag a label', () => {
  assert.deepEqual(Object.keys(hireReviewBn).sort(), Object.keys(hireReviewEn).sort());
  for (const [key, value] of Object.entries(hireReviewBn)) assert.match(value, /[ঀ-৿]/, key);
  for (const tag of [...HIRE_REVIEW_TAGS.SELLER, ...HIRE_REVIEW_TAGS.CREATOR]) {
    const key = `trust.tag.${tag}`;
    assert.ok(trustEn[key] ?? hireReviewEn[key], tag);
    assert.ok(trustBn[key] ?? hireReviewBn[key], tag);
  }
  for (const key of ['reviews', 'hires', 'onTime', 'rating', 'noReviews', 'mostSaid']) assert.ok(channelWords.bn[key], key);
});

test('the hire tags are the API’s, in its order', () => {
  const block = /^HIRE_TAGS[^{]*\{([\s\S]*?)^\}/m.exec(trust)[1];
  for (const side of ['SELLER', 'CREATOR']) {
    const own = new RegExp(`"${side}": \(([^)]*)\)`).exec(block)[1];
    assert.deepEqual([...HIRE_REVIEW_TAGS[side]], [...own.matchAll(/"(\w+)"/g)].map((m) => m[1]), side);
  }
  assert.deepEqual(toggleTag(HIRE_REVIEW_TAGS.SELLER, [], 'REAL_BUYERS'), []); // a V5 deal's tag
  let picked = [];
  for (const tag of HIRE_REVIEW_TAGS.CREATOR) picked = toggleTag(HIRE_REVIEW_TAGS.CREATOR, picked, tag);
  assert.equal(picked.length, MAX_TAGS);
});

test('the card says where the double-blind window stands', () => {
  const now = new Date('2026-12-09T06:00:00Z');
  const base = {
    state: 'OPEN', opens_at: '2026-12-09T05:00:00Z', closes_at: '2026-12-19T06:00:00Z', can_write: true, tags: [],
    mine: null, theirs_submitted: false, theirs: null, enabled: true,
  };
  const mine = { id: 'r', stars: 5 };
  assert.equal(reviewLine(undefined, now), null);
  assert.equal(reviewLine({ ...base, state: 'NOT_YET' }, now), null);
  assert.equal(reviewLine({ ...base, enabled: false }, now), null);
  assert.deepEqual(reviewLine(base, now), { key: 'hire.rv.open', n: 10 });
  assert.deepEqual(reviewLine({ ...base, theirs_submitted: true }, now), { key: 'hire.rv.theirs', n: 10 });
  assert.deepEqual(reviewLine({ ...base, mine, can_write: false }, now), { key: 'hire.rv.waiting', n: 10 });
  assert.equal(reviewLine({ ...base, mine, theirs: mine }, now).key, 'hire.rv.both');
  assert.equal(reviewLine({ ...base, state: 'CLOSED' }, now).key, 'hire.rv.closed');
  for (const key of ['open', 'theirs', 'waiting']) assert.match(hireReviewBn[`hire.rv.${key}`], /\{n\}/);
});

test('the public profile has a Reviews tab without a text, a shop or a job', () => {
  assert.ok(CHANNEL_TABS.includes('reviews'));
  const record = readFileSync(new URL('../../../backend/app/hires/reviews.py', import.meta.url), 'utf8');
  const recent = /"recent": \[([\s\S]*?)\n {12}\]/.exec(record)[1];
  assert.deepEqual([...recent.matchAll(/"(\w+)":/g)].map((m) => m[1]), ['stars', 'tags', 'month']);
});
