import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { greetingKey } from '../lib/seller-overview.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('Seller Home greets by the hour in Dhaka', () => {
  assert.equal(greetingKey(new Date('2026-12-13T02:00:00Z')), 'sh.morning'); // 08:00 Dhaka
  assert.equal(greetingKey(new Date('2026-12-13T08:00:00Z')), 'sh.afternoon'); // 14:00
  assert.equal(greetingKey(new Date('2026-12-13T14:00:00Z')), 'sh.evening'); // 20:00
});

test('D9/D10: /creators opens Find creators (a config redirect, R2 F1); creators and products are one screen each', () => {
  assert.match(src('next.config.ts'), /\.\.\.oldSellerRedirects\(\)/);
  const page = src('components/seller/creators/FindCreators.tsx');
  // U4 (D7): the feed is called only while selling through creators is open and the role can
  // view the market; otherwise the early-access state, never "Your role does not allow this".
  assert.match(page, /const feedOpen = featureState\(me, 'deals'\) === 'OPEN' && can\('market\.view'\);/);
  assert.match(page, /const matching = tab === 'you' && goal === SELL && feedOpen/);
  assert.match(page, /!browse \? <DealsNotOpen \/>/);
  // One read for the page: the search, or only its facts while the feed or the saved list stands there.
  assert.match(page, /ready \? \(matching \|\| tab === 'saved' \? FACTS : findPath\(find\)\) : null/);
  const work = src('components/seller/work/SellerWork.tsx');
  for (const part of ['<Jobs ', '<Products />', '<Sellers />', '<RequestCards />', '<Briefs />']) assert.ok(work.includes(part), part);
});

test('P4: the terms come once, right before the first deal goes live', () => {
  // Listings L-2: the wizard lives in components/listings/ListingWizard.tsx.
  const wizard = src('components/listings/ListingWizard.tsx');
  assert.match(wizard, /market\.data && !market\.data\.joined\) \{\s*setJoining\(true\)/);
  assert.match(wizard, /<JoinTerms/);
});

test('D6: ship by courier or by hand, close by hand, add with a creator code', () => {
  const page = src('components/seller/orders/SellerOrders.tsx');
  const panels = src('components/seller/orders/Panels.tsx');
  assert.match(page, /'\/market\/seller-orders'/);
  assert.match(page, /`\/consignments\/\$\{parcel\}\/outcome`/);
  assert.match(panels, /\/consignments\/orders\/\$\{order\.id\}\/dispatch/);
  assert.match(panels, /<CourierBooking/);
  assert.match(panels, /creator_code: form\.code\.trim\(\)/);
});

test('Seller Home reads one answer and real data only', () => {
  assert.match(src('components/seller/home/SellerHome.tsx'), /'\/market\/seller-home'/);
  for (const file of ['components/seller/home/SellerHome.tsx', 'components/seller/home/NewShop.tsx']) assert.doesNotMatch(src(file), /Math\.random|setTimeout\(/, file);
});

test('D8: Payments is network money; COD stays in the Workstation', () => {
  assert.match(src('components/seller/money/SellerMoney.tsx'), /payments-cod-line/);
});
