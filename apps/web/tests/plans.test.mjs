import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { bestPlan, breakEven, choosable, creditBars, creditLevel, feeChange, paidTime, planSaving, plansCopy } from '../lib/plans.ts';
import { creditLimit } from '../lib/credit-limit.ts';
import { parseSiteConfig } from '../lib/site-config.ts';

/** Plans, Free 15 % and SMS / call credit on the web (PLANS_PROMPT.md Q3). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
// The seeded book after the change (backend/tests/test_plans.py keeps it in sync).
const BOOK = JSON.parse(await read('./fixtures/price-body-plans.json'));
const PLANS = BOOK.plans;

test('the calculator picks Free, Growth and Pro at ৳5k, ৳20k and ৳60k', () => {
  assert.deepEqual(
    [500_000, 2_000_000, 6_000_000].map((g) => bestPlan(PLANS, g).code),
    ['free', 'starter', 'pro'],
  );
  // Break-evens ৳6,238 and ৳50,000; a tie goes to the cheaper plan.
  const [free, growth, pro] = choosable(PLANS);
  assert.equal(breakEven(free, growth), 623_750);
  assert.equal(breakEven(growth, pro), 5_000_000);
  assert.equal(bestPlan(PLANS, 0).code, 'free');
  // A plan off sale is never offered.
  assert.equal(bestPlan(PLANS.map((p) => (p.code === 'pro' ? { ...p, on_sale: false } : p)), 6_000_000).code, 'starter');
});

test('before the money the page says what happens to the days left, and where the paid time ends', async () => {
  const now = new Date('2027-01-05T06:00:00Z');
  const growth = { plan: 'starter', status: 'ACTIVE', source: 'manual_admin', period_end: '2027-12-31T06:00:00Z', left_days: { starter: 360, pro: 120 } };
  // Another plan: 120 days by price and the month that is bought.
  assert.deepEqual(paidTime(growth, 'pro', 1, now), { say: 'changeDays', left: 360, days: 120, end: '2027-06-04T06:00:00.000Z' });
  assert.equal(paidTime(growth, 'pro', 12, now).end, '2028-04-29T06:00:00.000Z');
  // The same plan: every day stays, counted from its own end.
  assert.deepEqual(paidTime(growth, 'starter', 1, now), { say: 'renewDays', left: 360, days: 360, end: '2028-01-30T06:00:00.000Z' });
  // In the days of grace the paid time is over: the new month starts now.
  const grace = { ...growth, period_end: '2027-01-04T06:00:00Z', left_days: { starter: 0, pro: 0 } };
  assert.deepEqual(paidTime(grace, 'starter', 1, now), { say: 'renewNow', left: 0, days: 0, end: '2027-02-04T06:00:00.000Z' });
  assert.equal(paidTime(grace, 'pro', 1, now), null);
  // A trial ends with the payment, on its own plan and on the other one.
  const trial = { plan: 'starter', status: 'TRIAL', trial: true, period_end: '2027-01-10T06:00:00Z', left_days: { starter: 0, pro: 0 } };
  for (const to of ['starter', 'pro']) assert.deepEqual(paidTime(trial, to, 1, now), { say: 'trialPaid', left: 0, days: 0, end: '2027-02-04T06:00:00.000Z' });
  // Nothing to say on Free, or when an older API does not tell.
  assert.equal(paidTime({ plan: 'free', status: 'none' }, 'pro', 1, now), null);
  assert.equal(paidTime({ plan: 'starter', status: 'ACTIVE' }, 'pro', 1, now), null);
  for (const locale of ['en', 'bn']) {
    const slots = { changeDays: ['left', 'from', 'days', 'name', 'date'], renewDays: ['left', 'name', 'date'], renewNow: ['name', 'date'], trialPaid: ['date'] };
    for (const [say, names] of Object.entries(slots)) {
      assert.deepEqual([...plansCopy[locale][say].matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort(), [...names].sort(), `${locale} ${say}`);
    }
  }
  // It stands before both ways to pay.
  const card = await read('../components/fees/PlansCard.tsx');
  assert.match(card, /<>\{time\}\{byTrx\}<\/>/);
  assert.match(card, /\{time\}\s*<OnlineCheckout/);
});

test('the plan a shop is on can be renewed, unless another service renews it', async () => {
  const card = await read('../components/fees/PlansCard.tsx');
  assert.match(card, /const renewsElsewhere = mine && options\.current\.source !== 'manual_admin' && !options\.current\.trial;/);
  assert.match(card, /plan\.code === 'free' \|\| renewsElsewhere \? null : options\.pay_with === 'TRX_ID' \?/);
  // Only a plan paid here "does not renew by itself".
  assert.match(card, /!current\.trial && current\.source === 'manual_admin' \?/);
  assert.match(card, /mine \? \(options\.current\.trial \? c\.keepTrial : c\.renew\)/);
  assert.deepEqual([plansCopy.en.renew, plansCopy.bn.renew], ['Renew', 'নবায়ন করুন']);
});

test('the save line appears only when a plan makes this deal cheaper', () => {
  const save = planSaving(PLANS, 'free', 300_000);
  assert.equal(save.plan.code, 'starter');
  assert.deepEqual([save.feePaisa, save.savePaisa], [21_000, 24_000]);
  // An offer that already made the fee 0: nothing to save.
  assert.equal(planSaving(PLANS, 'free', 300_000, 0), null);
  // On Pro there is no cheaper fee.
  assert.equal(planSaving(PLANS, 'pro', 300_000), null);
  assert.equal(planSaving(PLANS, 'free', 0), null);
});

test('the 15 % banner shows only before its day, and only when Free goes up', () => {
  const next = { effective_from: '2026-12-31T18:00:00+00:00', seller_fee_bps: 1500, plans: PLANS };
  const before = feeChange(next, 1000, new Date('2026-12-25T00:00:00Z'));
  assert.deepEqual([before.freeBps, before.plan.code, before.plan.seller_fee_bps], [1500, 'starter', 700]);
  assert.equal(feeChange(next, 1000, new Date('2027-01-01T00:00:00Z')), null);
  assert.equal(feeChange(next, 1500, new Date('2026-12-25T00:00:00Z')), null);
  assert.equal(feeChange(null, 1000, new Date()), null);
  assert.match(plansCopy.en.banner, /From \{date\} the Free fee is \{free\} — \{name\} keeps it at \{rate\}/);
});

test('credit bars by source and the low / empty levels', () => {
  const row = {
    kind: 'SMS',
    metered: true,
    sources: { plan: { included: 50, used: 40, left: 10 }, ad_bonus: 0, grants: 5, bought: 0 },
    total_left: 15,
    total_month: 75,
    per_day: 5,
    days_left: 3,
  };
  assert.deepEqual(creditBars(row), [
    { source: 'plan', units: 10, pct: 13 },
    { source: 'grants', units: 5, pct: 7 },
  ]);
  assert.equal(creditLevel(row, 20), 'low');
  assert.equal(creditLevel({ ...row, total_left: 0 }, 20), 'empty');
  assert.equal(creditLevel({ ...row, total_left: 60 }, 20), 'ok');
  assert.equal(creditLevel({ ...row, metered: false }, 20), 'free');
});

test('every limit error, the low-balance notification and the composers lead to Top up', async () => {
  assert.equal(creditLimit({ top_up: true, packs: [] }), true);
  assert.equal(creditLimit({ code: 'SOMETHING' }), false);
  const routes = await read('../lib/notifications.ts');
  assert.match(routes, /route === 'billing' && notification\.payload\?\.target\?\.action === 'top_up'\) return '\/workstation#top-up'/);
  assert.match(routes, /billing: '\/workstation#plans'/);
  for (const [file, pattern] of [
    ['../components/ui.tsx', /CREDIT_HREF/],
    ['../components/OrderPanel.tsx', /<TopUpLink \/>/],
    ['../app/(app)/(workstation)/campaigns/new/page.tsx', /<CreditBars kinds=\{\['SMS'\]\}/],
    ['../app/(app)/(workstation)/campaigns/[id]/page.tsx', /NO_SMS_CREDIT' \? <TopUpLink/],
    ['../app/(app)/(workstation)/settings/features/page.tsx', /<CreditBars kinds=\{\['CALLS'\]\}/],
    ['../app/(app)/(shared)/workstation/page.tsx', /id="top-up"/],
  ]) {
    assert.match(await read(file), pattern, file);
  }
  const strings = await read('../lib/campaign-strings.ts');
  assert.match(strings, /'cmp.blocker.NO_SMS_CREDIT': 'Out of SMS — top up to continue/);
  assert.match(strings, /'cmp.blocker.NO_SMS_CREDIT': 'এসএমএস শেষ — চালিয়ে যেতে টপ আপ করুন/);
});

test('the Play build is never sent to an outside payment for a plan', async () => {
  const card = await read('../components/fees/PlansCard.tsx');
  // WEB_ONLY / PLAY show words, no link and no form.
  const webOnly = card.slice(card.indexOf('data-testid="plan-web-only"') - 200, card.indexOf('data-testid="plan-web-only"') + 200);
  assert.doesNotMatch(webOnly, /href=|<Link|window\.open/);
  assert.match(card, /options\.pay_with === 'TRX_ID' \?/);
});

test('the site config gives plans, packs and the next version, or nothing half-read', () => {
  const pricing = {
    seller_fee_bps: 1000,
    creator_fee_bps: 0,
    vat_bps: 1500,
    benefits: { metered: false, sms_segments: 50, auto_calls: 20 },
    ad_bonus: { sms_per_1000: 50, calls_per_1000: 10, sms_cap: 500, calls_cap: 100 },
    plans: PLANS,
    packs: BOOK.packs,
    next: { version: 4, effective_from: '2026-12-31T18:00:00+00:00', seller_fee_bps: 1500, metered: true, plans: PLANS },
  };
  const got = parseSiteConfig({ pricing }).pricing;
  assert.deepEqual(got.plans.map((p) => p.code), ['free', 'starter', 'pro']);
  assert.equal(got.packs.length, BOOK.packs.length);
  assert.equal(got.next.seller_fee_bps, 1500);
  const broken = parseSiteConfig({ pricing: { ...pricing, plans: [{ ...PLANS[1], seller_fee_bps: '7' }], next: null } }).pricing;
  assert.deepEqual([broken.plans, broken.next], [[], null]);
  // An older API: no plans, still a price.
  const old = parseSiteConfig({ pricing: { ...pricing, plans: undefined, packs: undefined, next: undefined } }).pricing;
  assert.deepEqual([old.seller_fee_bps, old.plans, old.packs, old.next], [1000, [], [], null]);
});

test('C5: a plan promises calls and AI reading only where they run', async () => {
  const card = await read('../components/fees/PlansCard.tsx');
  assert.match(card, /on=\{options\.features\?\.auto_calls !== false\} why=\{c\.callsSoon\}/);
  assert.match(card, /on=\{options\.features\?\.ai_parse !== false\} why=\{c\.aiSoon\}/);
  assert.deepEqual([plansCopy.en.soon, plansCopy.bn.soon], ['Soon', 'শিগগির']);
  // The public fees page says it once, under the three plans.
  const { feeWords } = await import('../lib/fee-words.ts');
  assert.match(feeWords.en.available, /Automatic calls and AI work in shops where they are switched on/);
  assert.match(feeWords.bn.available, /যেসব দোকানে চালু আছে/);
});

test('E3, E8: a greyed Upgrade says why, and Top up always opens the packs', async () => {
  const card = await read('../components/fees/PlansCard.tsx');
  // Either way of paying is enough; with neither the button is grey and says why.
  assert.match(card, /const open = options\.available \|\| options\.online\?\.available === true;/);
  assert.match(card, /disabled=\{!open\}/);
  assert.match(card, /open \? null : \(\s*<span className="card__hint" id=/);
  assert.equal(plansCopy.en.payOff, "Payments open soon — we're adding our bKash/Nagad number");
  assert.match(plansCopy.bn.payOff, /বিকাশ\/নগদ/);
  // The section the links go to is there even while SMS and calls are free.
  const page = await read('../app/(app)/(shared)/workstation/page.tsx');
  assert.match(page, /\{owner && credit\.data \? \(\s*<div id="top-up">/);
  const { feesCopy } = await import('../lib/fees.ts');
  assert.match(feesCopy.en.packsAhead, /^Free until \{date\} — you can buy ahead/);
  assert.match(feesCopy.bn.packsAhead, /^\{date\} পর্যন্ত ফ্রি/);
});
