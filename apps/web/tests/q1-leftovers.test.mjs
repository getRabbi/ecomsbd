import assert from 'node:assert/strict';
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

test('Shop profile links to Reviews & badges', async () => {
  const page = await read('../app/(app)/(seller)/creators/shop-profile/page.tsx');
  assert.match(page, /href="\/creators\/reviews"/);
});
