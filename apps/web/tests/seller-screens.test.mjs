import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { closesByHand, orderStep, stepCounts } from '../lib/creator-orders.ts';
import { greetingKey } from '../lib/seller-overview.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('D6: each creator order sits in one step of Confirm → Ship → Delivered', () => {
  assert.equal(orderStep({ status: 'DRAFT', fulfillment_state: 'NOT_BOOKED' }), 'confirm');
  assert.equal(orderStep({ status: 'CONFIRMED', fulfillment_state: 'NOT_BOOKED' }), 'ship');
  assert.equal(orderStep({ status: 'CONFIRMED', fulfillment_state: 'IN_TRANSIT' }), 'way');
  assert.equal(orderStep({ status: 'COMPLETED', fulfillment_state: 'DELIVERED' }), 'delivered');
  assert.equal(orderStep({ status: 'COMPLETED', fulfillment_state: 'RETURNED' }), 'returned');
  assert.equal(orderStep({ status: 'CANCELLED', fulfillment_state: 'NOT_BOOKED' }), 'cancelled');
  const counts = stepCounts([
    { status: 'CONFIRMED', fulfillment_state: 'NOT_BOOKED' },
    { status: 'CONFIRMED', fulfillment_state: 'NOT_BOOKED' },
    { status: 'COMPLETED', fulfillment_state: 'DELIVERED' },
  ]);
  assert.equal(counts.ship, 2);
  assert.equal(counts.delivered, 1);
  assert.ok(closesByHand({ courier_provider: 'manual', fulfillment_state: 'BOOKED' }));
  assert.ok(!closesByHand({ courier_provider: 'steadfast', fulfillment_state: 'BOOKED' }));
  assert.ok(!closesByHand({ courier_provider: 'manual', fulfillment_state: 'DELIVERED' }));
});

test('Seller Home greets by the hour in Dhaka', () => {
  assert.equal(greetingKey(new Date('2026-12-13T02:00:00Z')), 'sh.morning'); // 08:00 Dhaka
  assert.equal(greetingKey(new Date('2026-12-13T08:00:00Z')), 'sh.afternoon'); // 14:00
  assert.equal(greetingKey(new Date('2026-12-13T14:00:00Z')), 'sh.evening'); // 20:00
});

test('D9/D10: /creators opens Explore (a config redirect, R2 F1); Creators and Deals are one screen each', () => {
  assert.match(src('next.config.ts'), /\.\.\.oldSellerRedirects\(\)/);
  const creatorTabs = src('components/network/CreatorTabs.tsx');
  for (const href of ["'/creators/explore'", "'/creators/explore?tab=following'", "'/creators/explore?tab=new'", "'/creators/explore?tab=saved'", "'/creators/explore?tab=search'", "'/creators/explore?tab=shortlists'"]) {
    assert.ok(creatorTabs.includes(href), href);
  }
  const explore = src('app/(app)/(seller)/creators/explore/page.tsx');
  assert.match(explore, /<CreatorTabs active=\{tab\}/);
  assert.match(explore, /<SellerFeed key=\{tab\} surface=\{tab as SellerSurface\} /);
  // U4 (D7): the feed is called only while creator deals are open and the role can
  // view the market; otherwise the early-access state, never "Your role does not allow this".
  assert.match(explore, /FEED_TABS\.has\(tab\) && feedOpen && \(tab !== 'for_you' \|\| matching\) \? \(\s*<SellerFeed/);
  assert.match(explore, /<DealsNotOpen \/>/);
  // The search reads only where browsing is open, and on For you only once something is chosen.
  assert.match(explore, /const main = browse && \(tab === 'search' \|\| \(tab === 'for_you' && feedOpen\)\);/);
  assert.match(explore, /main \? PLAIN : null/);
  assert.match(explore, /main && !matching && path !== PLAIN \? path : null/);
  const work = src('components/seller/work/SellerWork.tsx');
  for (const part of ['<Products />', '<Sellers />', '<Requests />', '<HireList />', '<Briefs />']) assert.ok(work.includes(part), part);
});

test('P4: the terms come once, right before the first deal goes live', () => {
  // Listings L-2: the wizard lives in components/listings/ListingWizard.tsx.
  const wizard = src('components/listings/ListingWizard.tsx');
  assert.match(wizard, /market\.data && !market\.data\.joined\) \{\s*setJoining\(true\)/);
  assert.match(wizard, /<JoinTerms/);
});

test('D6: ship by courier or by hand, close by hand, add with a creator code', () => {
  const orders = src('components/network/CreatorOrders.tsx');
  assert.match(orders, /'\/orders', \{ via_creator: true/);
  assert.match(orders, /\/consignments\/orders\/\$\{order\.id\}\/dispatch/);
  assert.match(orders, /\/consignments\/\$\{detail\.consignment_id\}\/outcome/);
  assert.match(orders, /<CourierBooking/);
  assert.match(orders, /creator_code: form\.code\.trim\(\)/);
});

test('Seller Home reads one answer and real data only', () => {
  assert.match(src('components/seller/home/SellerHome.tsx'), /'\/market\/seller-home'/);
  for (const file of ['components/seller/home/SellerHome.tsx', 'components/seller/home/NewShop.tsx', 'components/market-v2/SellerHome.tsx']) assert.doesNotMatch(src(file), /Math\.random|setTimeout\(/, file);
});

test('D8: Payments is network money; COD stays in the Workstation', () => {
  assert.match(src('app/(app)/(seller)/creators/money/page.tsx'), /pay\.codLine/);
});
