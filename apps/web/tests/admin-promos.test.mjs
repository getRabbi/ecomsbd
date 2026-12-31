import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import {
  bodyOf,
  changeText,
  flagText,
  formOf,
  fromDhakaInput,
  mathLines,
  newForm,
  paisaToTaka,
  percentToBps,
  planProblem,
  priceBody,
  priceDiff,
  priceForm,
  runwayDays,
  takaToPaisa,
  TEMPLATES,
  toCsv,
  toDhakaInput,
} from '../lib/admin-promos.ts';

/** Fees program P5: the admin pages for prices, promotions and codes. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
// Written by the API's own code: backend/tests/test_promotions.py checks that they still match.
const FIXTURES = JSON.parse(await read('./fixtures/promotion-math.json'));

test('money is typed in taka and sent in paisa', () => {
  for (const [text, paisa] of [['500', 50_000], ['1,250.5', 125_050], ['৳0.35', 35], ['0', 0], [' 12.34 ', 1234]]) {
    assert.equal(takaToPaisa(text), paisa, text);
    assert.equal(takaToPaisa(paisaToTaka(paisa)), paisa);
  }
  for (const text of ['', 'abc', '1.234', '-5', '1e3', '.5']) assert.equal(takaToPaisa(text), null, text);
  assert.equal(percentToBps('12.5 %'), 1250);
  // No amount is lost to binary fractions.
  for (let paisa = 0; paisa < 3000; paisa += 1) assert.equal(takaToPaisa(paisaToTaka(paisa)), paisa);
});

test('dates are Dhaka time both ways', () => {
  assert.equal(toDhakaInput('2027-01-31T18:00:00Z'), '2027-02-01T00:00');
  assert.equal(new Date(fromDhakaInput('2027-02-01T00:00')).toISOString(), '2027-01-31T18:00:00.000Z');
  assert.equal(fromDhakaInput(''), null);
});

test('every template is a body the API takes, and a saved row opens as the same form', () => {
  const bodies = TEMPLATES.map(({ name }) => bodyOf(newForm(Date.UTC(2027, 0, 1), name)));
  for (const [index, made] of bodies.entries()) {
    assert.ok('body' in made, `${TEMPLATES[index].name}: ${made.field}`);
    assert.deepEqual(bodyOf(formOf(made.body)), made);
  }
  assert.deepEqual(
    bodies.map(({ body }) => [body.type, body.benefit.kind, body.benefit.cap_paisa ?? body.benefit.sms]),
    [
      ['WELCOME_DEAL', 'FEE_SET_BPS', 50_000],
      ['FEE_HOLIDAY', 'FEE_SET_BPS', 100_000],
      ['FEE_HOLIDAY', 'FEE_PERCENT_OFF', 50_000],
      ['COUPON', 'FEE_SET_BPS', 30_000],
      ['COUPON', 'CREDIT_GRANT', 100],
    ],
  );
  assert.deepEqual(bodyOf({ ...newForm(0), budget: 'ten' }), { field: 'Budget' });
});

test('the math panel shows what the API counted', () => {
  assert.equal(FIXTURES.length, 3);
  const shown = FIXTURES.map(({ answer }) => mathLines(answer).map((line) => line.value));
  assert.deepEqual(shown, FIXTURES.map(({ shows }) => shows));
  const [known, guess] = FIXTURES.map(({ answer }) => mathLines(answer)[0].hint);
  assert.match(known, /usual deal of ৳2,000/);
  assert.match(guess, /no deals yet/);
});

test('how long a budget lasts at the speed it is used', () => {
  const row = { budget_paisa: 100_000, used_paisa: 20_000, activated_at: '2027-01-01T00:00:00Z' };
  assert.equal(runwayDays(row, Date.UTC(2027, 0, 11)), 40);
  assert.equal(runwayDays({ ...row, used_paisa: 0 }, Date.UTC(2027, 0, 11)), null);
  assert.equal(runwayDays({ ...row, activated_at: null }, 0), null);
});

test('an exported sheet runs no formula and keeps commas', () => {
  const sheet = toCsv([{ a: '=HYPERLINK(1)', b: 'x, "y"', c: -5, d: null }], ['a', 'b', 'c', 'd']);
  assert.equal(sheet, 'a,b,c,d\r\n\'=HYPERLINK(1),"x, ""y""",-5,');
});

test('a price draft goes out as it came in, within its bounds', async () => {
  const body = JSON.parse(await read('./fixtures/price-body.json'));
  const form = priceForm(body);
  assert.deepEqual(priceBody(form), { body });
  assert.equal(form.values.seller_fee_bps, '10');
  assert.equal(form.values['cost_basis.sms_paisa'], '0.35');
  assert.deepEqual(priceBody({ ...form, values: { ...form.values, seller_fee_bps: '26' } }), { field: 'Seller fee, VAT included' });
  const dearer = { ...body, seller_fee_bps: 1250, packs: body.packs.slice(1) };
  const diff = priceDiff(body, dearer).map(changeText);
  assert.deepEqual(diff, [
    { label: 'Seller fee, VAT included', old: '10 %', new: '12.5 %' },
    { label: 'Pack SMS_200', old: '200 SMS for ৳100', new: 'none' },
  ]);
});

test('a typed withdrawal fee goes out, an untouched one is left out', async () => {
  const body = JSON.parse(await read('./fixtures/price-body.json'));
  const form = priceForm(body);
  const typed = (text, from = form) => priceBody({ ...from, values: { ...from.values, payout_fee_bps: text } });
  assert.equal(form.values.payout_fee_bps, '0');
  assert.deepEqual(typed('0'), { body });
  assert.deepEqual(typed('2.5'), { body: { ...body, payout_fee_bps: 250 } });
  assert.deepEqual(typed('10.01'), { field: 'Withdrawal fee, VAT included (creators)' });
  // A book that has one sends every change of it, 0 too.
  const charged = priceForm({ ...body, payout_fee_bps: 250 });
  assert.equal(charged.values.payout_fee_bps, '2.5');
  assert.deepEqual(priceBody(charged), { body: { ...body, payout_fee_bps: 250 } });
  assert.deepEqual(typed('0', charged), { body: { ...body, payout_fee_bps: 0 } });
  // The least and the days: sent only when the book has them or somebody changed them.
  const rule = (path, text, from = form) => priceBody({ ...from, values: { ...from.values, [path]: text } });
  assert.equal('payout_min_paisa' in priceBody(form).body, false);
  assert.deepEqual(rule('payout_min_paisa', '1500'), { body: { ...body, payout_min_paisa: 150_000 } });
  assert.deepEqual(rule('payout_cooldown_days', '0'), { body: { ...body, payout_cooldown_days: 0 } });
  assert.deepEqual(rule('payout_min_paisa', '0'), { field: 'Least a creator can withdraw' });
  assert.deepEqual(rule('payout_cooldown_days', '91'), { field: 'Days between two withdrawals' });
  const ruled = priceForm({ ...body, payout_min_paisa: 100_000, payout_cooldown_days: 7 });
  assert.deepEqual(priceBody(ruled), { body: { ...body, payout_min_paisa: 100_000, payout_cooldown_days: 7 } });
  assert.deepEqual(priceDiff(body, { ...body, payout_fee_bps: 250 }).map(changeText), [
    { label: 'Withdrawal fee, VAT included (creators)', old: '0 %', new: '2.5 %' },
  ]);
});

test('plans go out as they came in, Free follows the top-level numbers, and the rules hold', async () => {
  // Written from the backend seed: backend/tests/test_plans.py checks that it still matches.
  const body = JSON.parse(await read('./fixtures/price-body-plans.json'));
  const form = priceForm(body);
  assert.deepEqual(priceBody(form), { body });
  assert.deepEqual(form.plans.map((plan) => plan.code), ['free', 'starter', 'pro']);
  assert.equal(form.plans[1].values.price_monthly_paisa, '499');
  assert.equal(form.plans[1].values.seller_fee_bps, '7');
  // Free's fee is the Fees field: change it there and Free follows.
  const lower = priceBody({ ...form, values: { ...form.values, seller_fee_bps: '12' } });
  assert.equal(lower.body.plans.find((plan) => plan.code === 'free').seller_fee_bps, 1200);
  // A dearer plan with a higher fee, or a year over 12 months, is refused before the API.
  const plans = (changes) => form.plans.map((plan) => (plan.code === 'pro' ? { ...plan, values: { ...plan.values, ...changes } } : plan));
  assert.deepEqual(priceBody({ ...form, plans: plans({ seller_fee_bps: '8' }) }), { field: 'Pro: a higher fee than a cheaper plan' });
  assert.deepEqual(priceBody({ ...form, plans: plans({ price_yearly_paisa: '20000' }) }), { field: 'Pro: a year costs at most 12 months' });
  assert.equal(planProblem(body.plans), null);
  // The history says what changed in words.
  const dearer = { ...body, plans: body.plans.map((plan) => (plan.code === 'starter' ? { ...plan, price_monthly_paisa: 59_900 } : plan)) };
  assert.deepEqual(priceDiff(body, dearer).map(changeText), [{ label: 'Growth: Month', old: '৳499', new: '৳599' }]);
  // An old book without plans stays without plans; the optional numbers are not added.
  const old = JSON.parse(await read('./fixtures/price-body.json'));
  assert.equal('plans' in priceBody(priceForm(old)).body, false);
  assert.equal('alerts' in priceBody(priceForm(old)).body, false);
});

test('a held use says why in words', () => {
  assert.match(flagText({ creator_young_shop_deals: 6 })[0], /already had 6 promoted deals/);
});

test('every page uses the shared sign-in and asks with no browser dialog', async () => {
  const pages = ['pricing', 'subscriptions', 'payments', 'promotions', 'promotions/[id]', 'promotions/review', 'coupons', 'early-access', 'access-requests', 'flags', 'jobs', 'support', 'people'];
  const menu = await read('../lib/admin-menu.ts');
  for (const name of pages) {
    const page = await read(`../app/admin/${name}/page.tsx`);
    assert.match(page, /useAdmin\(\)|useAdminData<|<CasePage/, name);
    assert.doesNotMatch(page, /type="password"|localStorage|window\.(prompt|confirm|alert)\(/, name);
    if (!name.includes('[')) assert.ok(menu.includes(`page: '/${name}', label:`), name);
  }
  // Writing is offered only to a token that may write.
  assert.match(await read('../app/admin/pricing/page.tsx'), /can\('admin\.pricing_write'\)/);
  assert.match(await read('../app/admin/promotions/page.tsx'), /can\('admin\.promo_write'\)/);
  const payments = await read('../app/admin/payments/page.tsx');
  assert.match(payments, /can\('admin\.provider_credentials_write'\)/);
  // An edited number loses the "I checked it" tick, and nothing is saved without one.
  assert.match(payments, /setRows\(next\);\s+setChecked\(false\);/);
  assert.match(payments, /disabled=\{busy \|\| !checked/);
  // F9: a switch, a retry and a payment decision are offered only to a token that may, and
  // approving takes the tick that the money was found.
  assert.match(await read('../app/admin/flags/page.tsx'), /can\('admin\.feature_flag_write'\)/);
  assert.match(await read('../app/admin/jobs/page.tsx'), /can\('admin\.repair_run'\)/);
  const list = await read('../components/admin/TrxPayments.tsx');
  assert.match(list, /can\('admin\.billing_grant'\)/);
  assert.match(list, /tick=\{`I found this TrxID and/);
  assert.doesNotMatch(await read('../components/admin/ReasonAction.tsx'), /window\.(prompt|confirm|alert)\(/);
});

test('E10: the admin token is not a sign-in a browser saves, and never goes into the address', async () => {
  const gate = await read('../components/admin/AdminConsole.tsx');
  assert.match(gate, /<form className="form" method="post" autoComplete="off"/);
  assert.match(gate, /name="ops-access-key"\s+autoComplete="off"\s+data-1p-ignore=""\s+data-lpignore="true"/);
  // The shop's own sign-in names its email field, so the browser pairs the password with it.
  assert.match(await read('../app/sign-in/page.tsx'), /type="email"\s+autoComplete=\{mode === 'signUp' \? 'email' : 'username'\}/);
});
