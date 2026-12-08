import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  BADGES, BOARD_METRICS, canJoin, CARD_STATES, cardActions, cardHeadline, hireGrowthBn, hireGrowthEn, MAX_SLOTS,
  swarmProblems, swarmShape,
} from '../lib/hire-growth.ts';
import { briefOf, emptyWizard, stepProblems } from '../lib/hire-work.ts';

/** V6 WP-H4: swarm, badges, boards and result cards on the web. */

const backend = (path) => readFileSync(new URL(`../../../backend/app/${path}`, import.meta.url), 'utf8');

test('every string has English and Bangla', () => {
  assert.deepEqual(Object.keys(hireGrowthBn).sort(), Object.keys(hireGrowthEn).sort());
  for (const [key, value] of Object.entries(hireGrowthBn)) assert.match(value, /[ঀ-৿]/, key);
  for (const badge of BADGES) assert.ok(hireGrowthEn[`hire.g.badge.${badge}`], badge);
});

test('badges, metrics, slots and card states mirror the API', () => {
  const growth = backend('creator_profiles/growth.py');
  const badges = /^BADGES = \(([^)]*)\)/m.exec(growth)[1];
  assert.deepEqual([...BADGES], [...badges.matchAll(/"(\w+)"/g)].map((m) => m[1]));
  const metrics = /^METRICS = \(([^)]*)\)/m.exec(growth)[1];
  assert.deepEqual([...BOARD_METRICS], [...metrics.matchAll(/"(\w+)"/g)].map((m) => m[1]));
  assert.equal(MAX_SLOTS, Number(/^MAX_SLOTS = (\d+)/m.exec(backend('hire_campaigns/brief.py'))[1]));
  const card = /class CardState\(StrEnum\):([\s\S]*?)\n\n\n/.exec(backend('hires/result_card.py'))[1];
  assert.deepEqual([...CARD_STATES], [...card.matchAll(/^ {4}([A-Z_]+) = "/gm)].map((m) => m[1]));
});

test('a swarm brief is one FLAT price times its slots (H12)', () => {
  assert.deepEqual(swarmShape(5, 200_000, 7), {
    pricing_mode: 'SWARM',
    pricing_models: ['FLAT'],
    fixed_terms: { model: 'FLAT', price_paisa: 200_000, settle_days: 7 },
    slots: 5,
    budget_paisa: 1_000_000,
    per_creator_max_paisa: 200_000,
  });
  assert.deepEqual(swarmProblems('1', 200_000), ['slots']);
  assert.deepEqual(swarmProblems('201', null), ['slots', 'swarmPrice']);
  assert.deepEqual(swarmProblems('20', 100), []);
  const today = '2026-12-08';
  const state = {
    ...emptyWizard(today), title: 'Eid swarm', category: 'mens-fashion', format: 'SHORT_VIDEO',
    platforms: ['youtube'], pricingMode: 'SWARM', slots: '4', fixedTerms: { model: 'FLAT', price_paisa: 150_000 },
    keyMessages: 'Say the code',
  };
  assert.deepEqual(stepProblems(state, 3, today), []);
  assert.deepEqual(stepProblems({ ...state, slots: '' }, 3, today), ['slots']);
  const brief = briefOf(state);
  assert.equal(brief.pricing_mode, 'SWARM');
  assert.equal(brief.budget_paisa, 600_000);
  assert.equal(brief.per_creator_max_paisa, 150_000);
  assert.deepEqual(brief.pricing_models, ['FLAT']);
  assert.equal(brief.slots, 4);
});

test('who may join, and each side’s result-card buttons', () => {
  const swarm = { slots: 3, slots_filled: 1, slots_left: 2, slot_price_paisa: 1 };
  assert.ok(canJoin({ swarm, accepting: true, reasons: [] }, false));
  assert.ok(!canJoin({ swarm, accepting: true, reasons: [] }, true));
  assert.ok(!canJoin({ swarm, accepting: true, reasons: ['NICHE'] }, false));
  assert.ok(!canJoin({ swarm: { ...swarm, slots_left: 0 }, accepting: true, reasons: [] }, false));
  assert.ok(!canJoin({ swarm: null, accepting: true, reasons: [] }, false));

  assert.deepEqual(cardActions({ side: 'CREATOR', state: 'MEASURING', result_card: null }), ['ask']);
  assert.deepEqual(cardActions({ side: 'CREATOR', state: 'PUBLISHED', result_card: null }), []);
  assert.deepEqual(cardActions({ side: 'CREATOR', state: 'SETTLED', result_card: 'REFUSED' }), []);
  assert.deepEqual(cardActions({ side: 'SELLER', state: 'SETTLED', result_card: 'REQUESTED' }), ['allow', 'refuse']);
  assert.deepEqual(cardActions({ side: 'SELLER', state: 'SETTLED', result_card: 'ALLOWED' }), ['refuse']);
  assert.deepEqual(cardActions({ side: 'SELLER', state: 'SETTLED', result_card: null }), []);

  const allowed = { state: 'ALLOWED', hire_id: 'h', views: 42_300, clicks: 10, orders: 47 };
  assert.deepEqual(cardHeadline(allowed), { key: 'hire.g.card.orders', n: 47 });
  assert.deepEqual(cardHeadline({ ...allowed, orders: 0 }), { key: 'hire.g.card.views', n: 42_300 });
  assert.deepEqual(cardHeadline({ ...allowed, orders: 0, views: null }), { key: 'hire.g.card.clicks', n: 10 });
  assert.equal(cardHeadline({ state: 'REQUESTED', hire_id: 'h' }), null);
  for (const key of ['hire.g.card.orders', 'hire.g.card.views', 'hire.g.card.clicks']) {
    assert.match(hireGrowthEn[key], /\{n\}/);
    assert.match(hireGrowthBn[key], /\{n\}/);
  }
});
