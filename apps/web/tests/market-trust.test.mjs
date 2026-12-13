import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { STUDIO_SECTIONS } from '../lib/market.ts';
import {
  BADGES,
  MAX_TAGS,
  REVIEW_TAGS,
  canSubmitReview,
  daysLeft,
  levelPercent,
  starLine,
  toggleTag,
  trustBn,
  trustEn,
} from '../lib/market-trust.ts';

/**
 * V5 WP-M6.1 in the workstation: the trust strings, review tags and form
 * rules, level progress, the level-up notice's link, the new pages.
 */

test('every trust string has English and Bangla, every tag and badge a label', () => {
  assert.deepEqual(Object.keys(trustBn).sort(), Object.keys(trustEn).sort());
  for (const [key, value] of Object.entries(trustBn)) {
    assert.ok(value.trim(), key);
  }
  for (const tag of [...REVIEW_TAGS.SELLER, ...REVIEW_TAGS.CREATOR]) {
    assert.ok(trustEn[`trust.tag.${tag}`], tag);
  }
  for (const badge of BADGES) {
    assert.ok(trustEn[`trust.badge.${badge}`] && trustEn[`trust.badge.how.${badge}`], badge);
  }
  for (const name of ['NEW', 'RISING', 'PRO', 'STAR']) {
    assert.match(trustBn[`trust.level.${name}`], /[ঀ-৿]/, name);
  }
});

test('the tags mirror the API: a side picks only its own, at most five', () => {
  // Mirrors backend/app/reviews/trust.py TAGS.
  const backend = readFileSync(new URL('../../../backend/app/reviews/trust.py', import.meta.url), 'utf8');
  for (const tag of [...REVIEW_TAGS.SELLER, ...REVIEW_TAGS.CREATOR]) {
    assert.ok(backend.includes(`"${tag}"`), tag);
  }
  assert.deepEqual(toggleTag('SELLER', [], 'PAYS_ON_TIME'), []);
  let picked = [];
  for (const tag of REVIEW_TAGS.SELLER) picked = toggleTag('SELLER', picked, tag);
  assert.equal(picked.length, MAX_TAGS);
  assert.deepEqual(toggleTag('SELLER', picked, picked[0]), picked.slice(1));
});

test('a review needs 1-5 stars and text within 500 characters', () => {
  assert.ok(!canSubmitReview(0, ''));
  assert.ok(canSubmitReview(1, '') && canSubmitReview(5, 'Great'));
  assert.ok(!canSubmitReview(6, ''));
  assert.ok(!canSubmitReview(4, 'x'.repeat(501)));
  assert.equal(starLine(4), '★★★★☆');
  assert.equal(starLine(0), '☆☆☆☆☆');
});

test('level progress and days left', () => {
  assert.equal(levelPercent({ delivered: 3, next: { min_delivered: 5 } }), 60);
  assert.equal(levelPercent({ delivered: 9, next: { min_delivered: 5 } }), 100);
  assert.equal(levelPercent({ delivered: 400, next: null }), 100);
  const now = new Date('2026-12-05T00:00:00Z');
  assert.equal(daysLeft('2026-12-06T12:00:00Z', now), 2);
  assert.equal(daysLeft('2026-12-04T00:00:00Z', now), 0);
  assert.equal(daysLeft(null, now), 0);
});

test('the level page is a Studio section and the level-up notice opens it', () => {
  assert.ok(STUDIO_SECTIONS.includes('level'));
  const routes = readFileSync(new URL('../lib/notifications.ts', import.meta.url), 'utf8');
  assert.match(routes, /market_studio_level: '\/studio\/level'/);
  for (const page of ['../app/(app)/(studio)/studio/level/page.tsx', '../app/(app)/(seller)/creators/reviews/page.tsx']) {
    const source = readFileSync(new URL(page, import.meta.url), 'utf8');
    assert.match(source, /PendingReviews/, page);
  }
  // The leaderboard never renders an amount.
  const views = readFileSync(new URL('../components/market/TrustViews.tsx', import.meta.url), 'utf8');
  assert.ok(!/formatPaisa|_paisa/.test(views));
});
