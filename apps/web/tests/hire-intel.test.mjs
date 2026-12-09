import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  BID_SORTS, budgetAdviceBody, budgetPaisa, exposurePercent, FIT_CHIPS, hireIntelBn, hireIntelEn, INVITE_TOP, memberKey,
  NOT_ENOUGH_DATA, percentOf, predictionBar, teamTotals, VALUE_BADGES, WHY_CHIPS,
} from '../lib/hire-intel.ts';

/** V6 Phase H5 on the web: predictions, advice, Value Score, team, recommendations. */

const backend = (path) => readFileSync(new URL(`../../../backend/app/${path}`, import.meta.url), 'utf8');

test('every string has English and Bangla', () => {
  assert.deepEqual(Object.keys(hireIntelBn).sort(), Object.keys(hireIntelEn).sort());
  for (const [key, value] of Object.entries(hireIntelBn)) assert.match(value, /[ঀ-৿]/, key);
  for (const [key, value] of Object.entries(hireIntelEn)) {
    const names = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    assert.deepEqual(names(hireIntelBn[key]), names(value), key);
  }
});

test('a prediction carries the keys the API sends (H5.1)', () => {
  const service = backend('discovery/hire/service.py');
  const view = /def view_prediction[\s\S]*?return \{([\s\S]*?)\n {4}\}/.exec(service)[1];
  const keys = [...view.matchAll(/^ {8}"(\w+)":/gm)].map((m) => m[1]);
  for (const key of ['platform', 'format', 'content', 'exposure', 'learned', 'videos', 'tier']) {
    assert.ok(keys.includes(key), key);
  }
  const quantiles = /def quantiles[\s\S]*?return \{([\s\S]*?)\}/.exec(backend('discovery/hire/predict.py'))[1];
  assert.deepEqual([...quantiles.matchAll(/"(\w+)":/g)].map((m) => m[1]), ['p10', 'p25', 'median', 'p75', 'p90']);
});

test('the P10–P90 bar and the exposure share', () => {
  assert.deepEqual(predictionBar({ p10: 7_708, p25: 9_834, median: 12_883, p90: 21_535 }), { p25: 15, median: 37 });
  assert.deepEqual(predictionBar({ p10: 100, p25: 100, median: 100, p90: 100 }), { p25: 50, median: 50 });
  assert.equal(exposurePercent({ exposure: 0.6 }), 60);
  assert.equal(exposurePercent({ exposure: 1 }), null);
});

test('advice bodies, bands and acceptance mirror the API (H5.2)', () => {
  assert.deepEqual(
    budgetAdviceBody({ budget: '10,000', format: 'MIDROLL_SEGMENT', platforms: ['youtube'], category: '' }),
    { budget_paisa: 1_000_000, format: 'MIDROLL_SEGMENT', platforms: ['youtube'], category: null },
  );
  assert.equal(budgetAdviceBody({ budget: '', format: 'X', platforms: ['youtube'], category: '' }), null);
  assert.equal(budgetAdviceBody({ budget: '500', format: 'X', platforms: [], category: '' }), null);
  assert.equal(percentOf(4_000), 40);
  const prices = backend('discovery/hire/prices.py');
  const band = /def as_dict[\s\S]*?return \{([\s\S]*?)\}/.exec(prices.slice(prices.indexOf('class Band')))[1];
  assert.deepEqual(
    [...band.matchAll(/"(\w+)":/g)].map((m) => m[1]),
    ['p25_paisa', 'median_paisa', 'p75_paisa', 'data_points'],
  );
  // No seed table (2026-12-09): below 30 market prices both advisors say "not enough data yet".
  assert.ok(!prices.includes('price_seeds') && !prices.includes('"SEED"'));
  assert.ok(hireIntelEn['hire.i.notEnoughData'] && hireIntelEn['hire.i.dataPoints']);
  for (const key of Object.keys(hireIntelEn)) assert.ok(!key.startsWith('hire.i.source.'), key);
  const advice = backend('discovery/hire/advice.py');
  assert.equal(NOT_ENOUGH_DATA, 'NOT_ENOUGH_DATA');
  for (const status of ['OK', 'NOT_ENOUGH_DATA', 'NO_PREDICTION', 'NO_API', 'NO_VIEWS']) {
    assert.ok(advice.includes(`"${status}"`), status);
  }
  for (const basis of ['CREATORS', 'BENCHMARK']) {
    assert.ok(advice.includes(`basis="${basis}"`), basis);
    assert.ok(hireIntelEn[`hire.i.basis.${basis}`], basis);
  }
  for (const key of ['creators', 'typical_price_paisa', 'views', 'clicks', 'orders', 'delivered_orders', 'rates']) {
    assert.ok(advice.includes(`"${key}":`), key);
  }
});

const listed = (file, name) => {
  const source = new RegExp(`^${name} = \\(([^)]*)\\)`, 'm').exec(backend(file))[1];
  return [...source.matchAll(/"(\w+)"/g)].map((m) => m[1]);
};

test('sorts, badges and the edited team (H5.3)', () => {
  assert.deepEqual([...BID_SORTS], listed('discovery/hire/bidscore.py', 'SORTS'));
  assert.deepEqual([...VALUE_BADGES], listed('discovery/hire/value.py', 'BADGES'));
  for (const s of BID_SORTS) assert.ok(hireIntelEn[`hire.i.sort.${s}`], s);
  for (const b of VALUE_BADGES) assert.ok(hireIntelEn[`hire.i.badge.${b}`], b);
  const team = {
    budget_paisa: 900_000,
    members: [{ bid_id: 'a', funding_paisa: 400_000 }, { bid_id: 'b', funding_paisa: 300_000 }],
  };
  assert.deepEqual(teamTotals(team, []), { count: 2, total_paisa: 700_000, left_paisa: 200_000 });
  assert.deepEqual(teamTotals(team, ['a']), { count: 1, total_paisa: 300_000, left_paisa: 600_000 });
  assert.equal(budgetPaisa('8,000'), 800_000);
  assert.equal(budgetPaisa('abc'), null);
  assert.equal(budgetPaisa(''), null);
});

test('why a brief suits a creator and a creator a brief (H5.4)', () => {
  assert.deepEqual([...FIT_CHIPS], listed('discovery/hire/match.py', 'FIT'));
  assert.deepEqual([...WHY_CHIPS], listed('discovery/hire/match.py', 'WHY'));
  for (const f of FIT_CHIPS) assert.ok(hireIntelEn[`hire.i.fit.${f}`], f);
  for (const w of WHY_CHIPS) assert.ok(hireIntelEn[`hire.i.why.${w}`], w);
  const match = backend('discovery/hire/match.py');
  for (const source of ['RATE_CARD', 'FAIR', 'BRIEF']) {
    assert.ok(match.includes(`"${source}"`), source);
    assert.ok(hireIntelEn[`hire.i.price.${source}`], source);
  }
  const view = /def view\(self\)[\s\S]*?return \{([\s\S]*?)\n {8}\}/.exec(match)[1];
  for (const key of ['handle', 'price_source', 'prediction', 'value', 'why', 'invite_capped']) {
    assert.ok(view.includes(`"${key}":`), key);
  }
  assert.equal(INVITE_TOP, Number(/^INVITE_TOP_MAX = (\d+)/m.exec(backend('discovery/recommend.py'))[1]));
  // A swarm's team has no bids: the handle is the key.
  assert.equal(memberKey({ bid_id: null, handle: 'rima' }), '@rima');
  const team = { budget_paisa: 400_000, members: [{ bid_id: null, handle: 'rima', funding_paisa: 200_000 }] };
  assert.deepEqual(teamTotals(team, ['@rima']), { count: 0, total_paisa: 0, left_paisa: 400_000 });
});
