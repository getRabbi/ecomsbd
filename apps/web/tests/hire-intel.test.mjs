import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { exposurePercent, hireIntelBn, hireIntelEn, predictionBar } from '../lib/hire-intel.ts';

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
