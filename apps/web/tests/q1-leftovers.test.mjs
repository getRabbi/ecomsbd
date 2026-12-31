import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { personasBn, personasEn } from '../lib/personas.ts';

/** Real-user QA Q-1 items 5–6: why the verification button waits, the shop rating on a deal, a way to Reviews. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('a Studio still at NONE is told how many checklist items are left before it can submit', async () => {
  assert.match(personasEn['net.v.finishFirst'], /\{n\}/);
  assert.match(personasBn['net.v.finishFirst'], /\{n\}/);
  const card = await read('../components/network/Verification.tsx');
  assert.match(card, /missing\.size > 0 \?[\s\S]*net\.v\.finishFirst/);
});

test('the Studio deal page shows the shop rating when the API sends one', async () => {
  const page = await read('../app/(app)/(studio)/studio/deals/[slug]/page.tsx');
  assert.match(page, /d\.seller_rating \?[\s\S]*data-testid="deal-rating"/);
});

test('The shop page has the reviews and the badges itself', async () => {
  const page = await read('../components/seller/shop/ShopPage.tsx');
  assert.match(page, /<Reviews \/>/);
  assert.match(await read('../components/seller/shop/Reviews.tsx'), /<SellerBadgesCard /);
});

/** Q-4: the later dictionary in lib/i18n.ts silently wins, so one key may live in one file only. */
test('Q-4: no string key is defined in two dictionary files', () => {
  const dir = new URL('../lib/', import.meta.url);
  const home = new Map();
  const twice = [];
  for (const file of readdirSync(dir).filter((name) => name.endsWith('.ts'))) {
    const keys = new Set([...readFileSync(new URL(file, dir), 'utf8').matchAll(/^\s*'([\w.]+)':\s*['"`]/gm)].map((m) => m[1]));
    for (const key of keys) {
      if (home.has(key)) twice.push(`${key}: ${home.get(key)} and ${file}`);
      else home.set(key, file);
    }
  }
  assert.ok(home.size > 2000, 'the key pattern still reads the dictionaries');
  assert.deepEqual(twice, []);
});

test('Q-4: Seller Home sits inside the padded content area like every other page', () => {
  assert.match(readFileSync(new URL('../components/seller/home/SellerHome.tsx', import.meta.url), 'utf8'), /className="content sf-page sl-home"/);
});

test('Q-4: loading chart bars stay grey, never brand orange like real numbers', () => {
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /\.bars__bar:not\(\.skeleton\) \{ background: var\(--brand\); \}/);
  assert.doesNotMatch(css, /\.bars__bar \{[^}]*background/);
});

test('Q-4: page cards get a gap and class-less form fields get the shared look, in both network shells', () => {
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /\.content:not\(\.stack, \.dc\) > \* \+ :is\(\.card, \.grid2\)/);
  assert.match(css, /textarea:not\(\[class\]\)/);
});

test('Q-3: the pay slider keeps a usable width, and two-column grids fit a card on a phone', () => {
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /\.slideconfirm \{[^}]*min-width: min\(100%, 240px\)/);
  assert.match(css, /\.grid2 \{[^}]*minmax\(min\(100%, 340px\), 1fr\)/);
  assert.match(readFileSync(new URL('../components/glass/SlideToConfirm.tsx', import.meta.url), 'utf8'), /className="slideconfirm"/);
});
