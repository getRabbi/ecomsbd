import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  ASPECTS, cssColour, fitFont, MIN_ON_SCREEN, ovBn, ovEn, pngName, qrGeometry, QUIET, slotTexts, TEXT_SLOTS,
} from '../lib/overlay.ts';

/** V6 WP-H3.2: Overlay Studio on the web. */

const backend = (path) => readFileSync(new URL(`../../../backend/app/${path}`, import.meta.url), 'utf8');

test('every string has English and Bangla', () => {
  assert.deepEqual(Object.keys(ovBn).sort(), Object.keys(ovEn).sort());
  for (const [key, value] of Object.entries(ovBn)) assert.match(value, /[ঀ-৿]/, key);
});

test('slots, sizes and on-screen minimums mirror the API', () => {
  const slots = /TEXT_SLOTS = \(([^)]*)\)/.exec(backend('overlay_studio/templates.py'))[1];
  assert.deepEqual([...TEXT_SLOTS], [...slots.matchAll(/"(\w+)"/g)].map((m) => m[1]));
  const yaml = backend('overlay_studio/templates.yaml');
  for (const aspect of ASPECTS) assert.ok(yaml.includes(`"${aspect}":`), aspect);
  for (const [, slot] of yaml.matchAll(/type: text, slot: (\w+)/g)) assert.ok(TEXT_SLOTS.includes(slot), slot);
  const formats = backend('hires/formats.yaml');
  const minimums = {};
  for (const block of formats.split('\n  - code: ').slice(1)) {
    const seconds = /min_on_screen_seconds: (\d+)/.exec(block);
    if (seconds) minimums[block.split('\n')[0].trim()] = Number(seconds[1]);
  }
  assert.deepEqual(MIN_ON_SCREEN, minimums);
});

test('slot words, font fitting, QR geometry and colours', () => {
  const t = (key, values) => (key === 'ov.codeLine' ? `Code ${values.code}` : key);
  const money = (paisa) => `৳${paisa / 100}`;
  const kit = { title: 'Panjabi', price_paisa: 150_000, code: 'RIMA10', link_text: 'ecomsbd.com/go/AB12CD3', message: null };
  assert.deepEqual(slotTexts(kit, t, money), {
    title: 'Panjabi', price: '৳1500', code_line: 'Code RIMA10', cta: 'ov.cta', message: 'ov.defaultMessage',
    link: 'ecomsbd.com/go/AB12CD3',
  });
  assert.equal(slotTexts({ ...kit, code: null, price_paisa: null }, t, money).code_line, 'ov.scanLine');
  assert.equal(slotTexts({ ...kit, price_paisa: null }, t, money).price, '');

  const measure = (text, px) => text.length * px * 0.5;
  assert.equal(fitFont('short', 50, 1000, measure), 50);
  assert.equal(fitFont('a much longer product title here', 50, 500, measure), 30); // never below 60 %
  assert.ok(measure('twelve chars', fitFont('twelve chars', 60, 300, measure)) <= 300);

  const { cell, offset } = qrGeometry(156, 29);
  assert.equal(cell, 4);
  assert.ok(offset >= cell * QUIET && offset + 29 * cell <= 156 - cell * QUIET + 4);
  assert.equal(cssColour('#111827'), '#111827');
  assert.equal(cssColour('#11182780'), 'rgba(17, 24, 39, 0.502)');
  assert.equal(pngName('CORNER_BADGE', '9:16', 'RIMA10'), 'ecomsbd-corner_badge-1080x1920-RIMA10.png');
});
