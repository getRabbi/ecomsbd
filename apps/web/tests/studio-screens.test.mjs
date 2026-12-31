import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { profileCompleteness, PROFILE_ITEMS } from '../lib/shop-profile.ts';
import { currentStep, hasMoney, homeSteps, pipeline } from '../lib/studio-home.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('P5: Studio money pipeline from the earnings buckets', () => {
  const now = new Date('2026-12-13T00:00:00Z');
  const steps = pipeline(
    {
      buckets: {
        tracked: { count: 1, amount_paisa: 1000 },
        pending: { count: 1, amount_paisa: 500 },
        on_hold: { count: 2, amount_paisa: 4000 },
        due: { count: 1, amount_paisa: 3000 },
        available: { count: 1, amount_paisa: 200 },
        paid: { count: 3, amount_paisa: 9000 },
      },
      open_clawbacks_paisa: 0,
      months: [],
      next_releases: [{ commission_id: 'c', hold_until: '2026-12-16T00:00:00Z', amount_paisa: 4000 }],
      settlement_mode: 'DIRECT',
    },
    now,
  );
  assert.deepEqual(steps.map((s) => [s.key, s.amount_paisa]), [['way', 1500], ['hold', 4000], ['due', 3200], ['paid', 9000]]);
  assert.equal(steps[1].safeInDays, 3);
  assert.deepEqual(pipeline(null, now).map((s) => s.amount_paisa), [0, 0, 0, 0]);
});

test('money paid straight for hires is paid money too', () => {
  const now = new Date('2026-12-24T00:00:00Z');
  const base = { open_clawbacks_paisa: 0, months: [], next_releases: [], settlement_mode: 'DIRECT' };
  const both = pipeline({ ...base, buckets: { paid: { count: 3, amount_paisa: 9000 } }, hires_paid: { count: 1, amount_paisa: 400_000 } }, now);
  assert.deepEqual([both[3].amount_paisa, both[3].count, both[3].hires], [409_000, 3, 1]);
  const only = pipeline({ ...base, buckets: {}, hires_paid: { count: 1, amount_paisa: 400_000 } }, now);
  assert.equal(currentStep(only), 'paid');
});

test("with escrow Home shows the balance, not the orders' sums", () => {
  const now = new Date('2026-12-24T00:00:00Z');
  const base = { open_clawbacks_paisa: 0, months: [], next_releases: [], buckets: { due: { count: 3, amount_paisa: 9000 }, on_hold: { count: 1, amount_paisa: 700 } } };
  const balance = { available_paisa: 376_420, paid_total_paisa: 550_100 };
  const held = homeSteps({ ...base, settlement_mode: 'ESCROW', balance }, now);
  assert.deepEqual(held.map((s) => [s.key, s.amount_paisa, s.held ?? false]), [['way', 0, false], ['hold', 700, false], ['due', 376_420, true], ['paid', 550_100, true]]);
  assert.equal(currentStep(held), 'due');
  // Nothing to withdraw: the money on hold leads, and an empty balance has no box.
  const empty = homeSteps({ ...base, settlement_mode: 'ESCROW', balance: { available_paisa: 0 } }, now);
  assert.equal(currentStep(empty), 'hold');
  assert.deepEqual(empty.filter(hasMoney).map((s) => s.key), ['hold']);
  // A shop that pays straight: the balance is not looked at.
  assert.deepEqual(homeSteps({ ...base, settlement_mode: 'DIRECT', balance }, now), pipeline({ ...base, settlement_mode: 'DIRECT' }, now));
});

test('P5: shop profile completeness names what is missing', () => {
  assert.equal(profileCompleteness(null).percent, 0);
  const half = profileCompleteness({ joined: true, terms_version: '1', public_page_enabled: false, public_slug: null, public_name: 'Sita', about_bn: 'শাড়ি', shop_category: 'Fashion', city: 'Dhaka' });
  assert.equal(half.percent, 50);
  assert.deepEqual(half.missing, ['logo', 'cover', 'facebook', 'website']);
  assert.equal(PROFILE_ITEMS.length, 8);
});

test('P5: the shop page has its own page; each line saves only its own fields', () => {
  assert.match(src('lib/nav.ts'), /href: '\/creators\/shop-profile', labelKey: 'nav\.shopPage'/);
  const part = src('components/seller/shop/EditPart.tsx');
  assert.match(part, /\/market\/settings\/images\/\$\{kind\}/);
  assert.match(part, /api\.patch<MarketSettings>\('\/market\/settings', draft\)/);
  assert.match(src('components/AppSettings.tsx'), /href="\/creators\/settings"/);
});

test('D11/M1: Opportunities is the feed; briefs only while open, else early access in Paid work', () => {
  const page = src('app/(app)/(studio)/studio/opportunities/page.tsx');
  assert.match(page, /<Feed paidWork=\{briefs \? <Briefs \/> : <PaidWorkCard state="EARLY_ACCESS"/);
  const feed = src('components/market/StudioFeed.tsx');
  assert.match(feed, /\['for_you', 'following', 'new', 'paid_work', 'saved'\]/);
  assert.match(feed, /\/market\/paid-work\/interest/);
  assert.match(feed, /api\.delete\(`\/market\/listings\/\$\{item\.id\}\/hide`\)/);
});

test('P5: Studio brands show the shop profile', () => {
  assert.match(src('app/(app)/(studio)/studio/brands/page.tsx'), /<ShopProfile shop=/);
  const shop = src('components/market-v2/ShopProfile.tsx');
  assert.match(shop, /shop\.cover_url/);
  assert.match(shop, /brand-about/);
});
