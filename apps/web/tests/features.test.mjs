import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { featureOpen, featureState, gateOfState, isEarly } from '../lib/features.ts';
import { hasFilters, NO_FILTERS } from '../lib/hire-explore.ts';

const me = (extra = {}) => ({
  tenant_id: 't1',
  tenants: [{ id: 't1', kind: 'SELLER' }],
  network_status: 'APPROVED',
  ...extra,
});

test('D7: network_features is the one source when the API sends it', () => {
  const m = me({ network_features: { campaigns: 'EARLY_ACCESS', direct_hire: 'OPEN' }, hire_available: true });
  assert.equal(featureState(m, 'campaigns'), 'EARLY_ACCESS');
  assert.equal(featureOpen(m, 'campaigns'), false);
  assert.equal(featureOpen(m, 'direct_hire'), true);
  assert.equal(featureState(null, 'deals'), null);
});

test('D7: an older API falls back to the old capability fields', () => {
  assert.equal(featureState(me({ market_available: true }), 'deals'), 'OPEN');
  assert.equal(featureState(me({ hire_available: false }), 'campaigns'), 'EARLY_ACCESS');
  assert.equal(featureState(me({ network_status: 'REQUESTED' }), 'deals'), 'PENDING');
  assert.equal(featureState(me({ network_status: 'NONE' }), 'deals'), 'NEEDS_APPROVAL');
  assert.equal(featureState(me({ network_features: { deals: 'BOGUS' }, market_available: true }), 'deals'), 'OPEN');
});

test('D7: states map to action gates and the early-access screen', () => {
  assert.equal(gateOfState('OPEN'), 'open');
  assert.equal(gateOfState('PENDING'), 'pending');
  assert.equal(gateOfState('DECLINED'), 'declined');
  assert.equal(gateOfState('NEEDS_APPROVAL'), 'request');
  assert.equal(gateOfState('EARLY_ACCESS'), 'closed');
  assert.ok(isEarly('EARLY_ACCESS') && isEarly('COMING_SOON') && !isEarly('OPEN'));
});

test('D9: "Clear filters" only when a filter is set (sort is not one)', () => {
  assert.equal(hasFilters(NO_FILTERS), false);
  assert.equal(hasFilters({ ...NO_FILTERS, sort: 'new' }), false);
  assert.equal(hasFilters({ ...NO_FILTERS, niche: 'fashion' }), true);
  assert.equal(hasFilters({ ...NO_FILTERS, verified: true }), true);
});

test('D7: no screen reads hire_available / market_available directly', () => {
  const files = [
    'app/(app)/(seller)/creators/layout.tsx', 'app/(app)/(seller)/creators/explore/page.tsx',
    'app/(app)/(seller)/creators/profile/page.tsx', 'app/(app)/(seller)/home/page.tsx',
    'app/(app)/(studio)/studio/brands/page.tsx', 'app/(app)/(workstation)/orders/page.tsx',
    'components/market/DealShare.tsx', 'components/market/OrderCreatorLine.tsx', 'components/OrderComposer.tsx',
  ];
  for (const file of files) {
    const src = readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
    assert.doesNotMatch(src, /me\?\.(hire|market)_available/, file);
  }
});

test('D7: API errors show message_bn when the UI is Bangla', () => {
  const src = readFileSync(new URL('../lib/api.ts', import.meta.url), 'utf8');
  assert.match(src, /uiLocale\(\) === 'bn' \? body\.message_bn/);
});
