import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { closesByHand, orderStep, stepCounts } from '../lib/creator-orders.ts';
import { barHeights, change, greetingKey, needsToday } from '../lib/seller-overview.ts';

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

test('Seller Home numbers: change, bars, needs, greeting', () => {
  assert.equal(change(12, 10), 20);
  assert.equal(change(5, 0), null);
  assert.deepEqual(barHeights([{ orders: 0 }, { orders: 2 }, { orders: 4 }]), [0, 50, 100]);
  assert.deepEqual(barHeights([{ orders: 0 }]), [0]);
  assert.deepEqual(needsToday({ toShip: 0, requests: 0, statementsDue: 0, unread: 0 }), []);
  const rows = needsToday({ toShip: 3, requests: 0, statementsDue: 1, unread: 2 });
  assert.deepEqual(rows.map((r) => r.key), ['ship', 'statement', 'messages']);
  assert.equal(rows[0].href, '/creators/deals?tab=orders');
  // An order from the deal's order page waits in the Inbox: first, since nothing ships before it.
  const waiting = needsToday({ toCheck: 1, toShip: 3, requests: 0, statementsDue: 0, unread: 0 });
  assert.deepEqual(waiting.map((r) => [r.key, r.href]), [['check', '/inbox'], ['ship', '/creators/deals?tab=orders']]);
  // Reviews to write come last, and only when there is one.
  const review = needsToday({ toShip: 0, requests: 0, statementsDue: 0, unread: 1, toReview: 2 });
  assert.deepEqual(review.map((r) => [r.key, r.count, r.href]), [['messages', 1, '/creators/inbox'], ['reviews', 2, '/creators/reviews']]);
  assert.equal(greetingKey(new Date('2026-12-13T02:00:00Z')), 'sh.morning'); // 08:00 Dhaka
  assert.equal(greetingKey(new Date('2026-12-13T08:00:00Z')), 'sh.afternoon'); // 14:00
  assert.equal(greetingKey(new Date('2026-12-13T14:00:00Z')), 'sh.evening'); // 20:00
});

test('D9/D10: /creators opens Explore (a config redirect, R2 F1); Creators and Deals are one screen each', () => {
  assert.match(src('next.config.ts'), /\['\/creators', '\/creators\/explore'\]/);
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
  const tabs = src('components/network/DealTabs.tsx');
  for (const href of ["'/creators/deals'", "'/creators/applications'", "'/creators/contracts'", "'/creators/deals?tab=orders'"]) {
    assert.ok(tabs.includes(href), href);
  }
  for (const file of ['app/(app)/(seller)/creators/applications/page.tsx', 'app/(app)/(seller)/creators/contracts/page.tsx', 'app/(app)/(seller)/creators/deals/page.tsx']) {
    assert.match(src(file), /<DealTabs active=/, file);
  }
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

test('Seller Home reads the overview endpoint and real data only', () => {
  const blocks = src('components/network/SellerHomeBlocks.tsx');
  assert.match(blocks, /'\/market\/seller\/overview'/);
  assert.match(blocks, /category: 'MARKET'/);
  assert.doesNotMatch(blocks, /Math\.random|setTimeout\(/);
  assert.doesNotMatch(src('components/market-v2/SellerHome.tsx'), /Math\.random|setTimeout\(/);
});

test('D8: Payments is network money; COD stays in the Workstation', () => {
  assert.match(src('app/(app)/(seller)/creators/money/page.tsx'), /pay\.codLine/);
});
