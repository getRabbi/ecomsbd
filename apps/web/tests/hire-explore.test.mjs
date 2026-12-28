import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  EXPLORE_REASONS, EXPLORE_SORTS, exploreBn, exploreEn, exploreQuery, leadStat, NO_FILTERS, toggleCompare,
} from '../lib/hire-explore.ts';

/** V6 WP-H1.4: the Explore query, comparison and card rules. */

test('every Explore string has English and Bangla', () => {
  assert.deepEqual(Object.keys(exploreBn).sort(), Object.keys(exploreEn).sort());
  for (const [key, value] of Object.entries(exploreBn)) assert.match(value, /[ঀ-৿]/, key);
});

test('sorts and reasons mirror the API', () => {
  const engine = readFileSync(new URL('../../../backend/app/creator_profiles/explore.py', import.meta.url), 'utf8');
  const sorts = /SORTS = \(([^)]+)\)/.exec(engine)[1];
  assert.deepEqual([...sorts.matchAll(/"(\w+)"/g)].map((m) => m[1]), [...EXPLORE_SORTS]);
  const reasons = [...engine.matchAll(/reasons\.append\("(\w+)"\)/g)].map((m) => m[1]);
  assert.deepEqual(reasons, [...EXPLORE_REASONS]);
  for (const reason of reasons) assert.ok(exploreEn[`hire.ex.reason.${reason}`], reason);
});

test('the query leaves out blanks and junk, and sends the price in paisa', () => {
  assert.equal(exploreQuery(NO_FILTERS), 'sort=recommended');
  const query = new URLSearchParams(exploreQuery(
    { ...NO_FILTERS, q: ' rima ', platform: 'youtube', verified: true, min_followers: '1e9', min_median_views: '5000', max_price: '3000' },
    24,
  ));
  assert.equal(query.get('q'), 'rima');
  assert.equal(query.get('min_followers'), null);
  assert.equal(query.get('min_median_views'), '5000');
  assert.equal(query.get('max_price_paisa'), '300000');
  assert.equal(query.get('offset'), '24');
  // The format is about the order "Lowest price", never a filter.
  assert.equal(exploreQuery({ ...NO_FILTERS, sort: 'lowest_price' }, 0, 'STORY_SET'), 'sort=lowest_price&price_format=STORY_SET');
  assert.equal(exploreQuery(NO_FILTERS, 0, 'STORY_SET'), 'sort=recommended');
});

test('at most four creators are compared', () => {
  const [a, b, c, d, e] = ['a', 'b', 'c', 'd', 'e'].map((handle) => ({ handle }));
  const four = [a, b, c, d].reduce((all, one) => toggleCompare(all, one), []);
  assert.deepEqual(toggleCompare(four, e), four);
  assert.deepEqual(toggleCompare(four, b), [a, c, d]);
  // A phone has room for three.
  assert.deepEqual(toggleCompare([a, b, c], d, 3), [a, b, c]);
});

test('a card leads with a proven channel, not the biggest claim', () => {
  const stat = { title: null, handle: null, url: 'x', engagement_bps: null, read_at: null };
  const lead = leadStat([
    { ...stat, platform: 'facebook_page', followers: 900000, source: 'L0', median_views: null },
    { ...stat, platform: 'youtube', followers: 12000, source: 'L1', median_views: 5000 },
  ]);
  assert.equal(lead.platform, 'youtube');
  assert.equal(leadStat([]), null);
});
