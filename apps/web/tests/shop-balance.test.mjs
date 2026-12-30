import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';

import { termsSections } from '../app/terms/content.ts';
import { methodName, ONLINE_PURPOSES, refundEffect } from '../lib/admin-online.ts';
import { methodKey } from '../lib/manual-payment.ts';
import { itemName, resultText, samePurchase } from '../lib/online-pay.ts';
import { BALANCE_TEXT_REVIEWED, balanceTerms } from '../lib/online-payment-terms.ts';
import { amountOk, balanceCopy, balanceShown, canAdd, entryName, quickAmounts, renewalSays, renewalWarns, renewsByItself, typedPaisa } from '../lib/shop-balance.ts';

/** The shop's balance and a plan that renews from it. Every value here is invented. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const OFF = { available: false, reason: 'FEATURE_OFF', merchant_name: null };
const ON = { available: true, reason: null, merchant_name: 'Invented Traders' };
const PLAN = { code: 'starter', name_en: 'Growth', name_bn: 'গ্রোথ', price_monthly_paisa: 49_900, price_yearly_paisa: 499_000, ends_at: '2027-01-29T06:00:00Z' };
const VIEW = {
  enabled: true,
  balance_paisa: 0,
  min_top_up_paisa: 10_000,
  max_top_up_paisa: 2_000_000,
  room_paisa: 5_000_000,
  auto_renew: false,
  auto_period: null,
  auto_price_paisa: null,
  next_renewal: null,
  plan: PLAN,
  online: ON,
  accounts: [],
  entries: [],
};
const of = (part) => ({ ...VIEW, ...part });
const next = (state, short = 0) => ({ state, amount_paisa: 49_900, short_paisa: short, months: 1, at: PLAN.ends_at });

test('a shop without a balance sees nothing while it is off, and its money is never hidden', () => {
  assert.equal(balanceShown(null), false);
  assert.equal(balanceShown(of({ enabled: false })), false);
  assert.equal(balanceShown(of({ enabled: true })), true);
  assert.equal(balanceShown(of({ enabled: false, balance_paisa: 100 })), true);
  assert.equal(balanceShown(of({ enabled: false, auto_renew: true })), true);
  assert.equal(canAdd(of({ enabled: false })), false);
  assert.equal(canAdd(of({ online: OFF })), false);
  assert.equal(canAdd(of({ online: OFF, accounts: [{ method: 'BKASH', number: '01700000000', label: '' }] })), true);
  assert.equal(canAdd(of({ room_paisa: 5_000 })), false);
});

test('amounts are whole taka in either script, inside the limits', () => {
  assert.equal(typedPaisa('৫০০'), 50_000);
  assert.equal(typedPaisa(' ৳1,250 '), 125_000);
  for (const bad of ['', '10.5', '-5', 'abc', '1e3']) assert.equal(typedPaisa(bad), null, bad);
  assert.equal(amountOk(VIEW, 9_900), false);
  assert.equal(amountOk(VIEW, 10_000), true);
  assert.equal(amountOk(VIEW, 2_000_100), false);
  assert.equal(amountOk(of({ room_paisa: 20_000 }), 30_000), false);
  assert.equal(amountOk(VIEW, null), false);
});

test('the amounts to choose from start with what the next renewal lacks', () => {
  assert.deepEqual(quickAmounts(VIEW), [49_900, 499_000]);
  assert.deepEqual(quickAmounts(of({ balance_paisa: 20_050, auto_renew: true, next_renewal: next('SHORT', 29_850) })), [29_900, 479_000]);
  // Less than the smallest top-up is missing: the smallest top-up.
  assert.equal(quickAmounts(of({ balance_paisa: 45_000, auto_renew: true, next_renewal: next('SHORT', 4_900) }))[0], 10_000);
  // A month is already covered: one more month, not the smallest top-up.
  assert.deepEqual(quickAmounts(of({ balance_paisa: 49_900 })), [49_900, 449_100]);
  assert.deepEqual(quickAmounts(of({ plan: null })), [50_000, 100_000, 200_000]);
});

test('a renewal is promised only when it will be tried, and missing money warns in the last days', () => {
  assert.equal(renewalSays(VIEW), null);
  const said = { READY: 'ready', SHORT: 'short', CONFIRM: 'confirm' };
  for (const [state, says] of Object.entries(said)) {
    const view = of({ auto_renew: true, next_renewal: next(state) });
    assert.equal(renewalSays(view), says);
    assert.equal(renewsByItself(view), state !== 'CONFIRM');
    assert.equal(renewalWarns(view, new Date('2027-01-10T00:00:00Z')), state === 'CONFIRM');
    assert.equal(renewalWarns(view, new Date('2027-01-28T00:00:00Z')), state !== 'READY');
  }
  assert.equal(renewalSays(of({ auto_renew: true })), 'paused');
  assert.equal(renewsByItself(null), false);
});

test('the yes names the price, the day, the plan and that it goes on until turned off', () => {
  for (const locale of ['en', 'bn']) {
    for (const part of ['{date}', '{price}', '{name}', '{length}']) assert.ok(balanceCopy[locale].autoYes.includes(part), `${locale} ${part}`);
    assert.deepEqual(Object.keys(balanceCopy[locale].kinds), ['TOP_UP', 'RENEWAL', 'PAID_BACK', 'CORRECTION', 'TOP_UP_REFUNDED']);
    assert.ok(entryName({ kind: 'SOMETHING_NEW' }, locale));
  }
  assert.deepEqual(Object.keys(balanceCopy.en).sort(), Object.keys(balanceCopy.bn).sort());
  const card = read('components/fees/BalanceCard.tsx');
  assert.match(card, /on: true, period, expected_price_paisa: price/);
  // Turning it off needs no switch and no plan, only that it is on.
  assert.match(card, /\{says \? \(\s*<button[^>]*onClick=\{\(\) => void set\(\{ on: false \}\)\}/);
});

test('a top-up is its own purchase on the payment page', () => {
  const payment = {
    merchant_txn_id: '12345678901234567890', state: 'PAID', purpose: 'BALANCE', plan_code: null, months: null, pack_code: null, units: null,
    invoice_id: null, invoice_month: null, name_en: 'Shop balance', name_bn: 'শপের ব্যালেন্স', amount_paisa: 125_000, created_at: '2026-12-30T06:00:00Z',
    money_received: true, paid_at: '2026-12-30T06:05:00Z', review: null, valid_until: null, checking: false, last_checked_at: null,
    refund_requested_at: null, refunded_at: null,
  };
  assert.equal(samePurchase(payment, { top_up_paisa: 125_000 }), true);
  assert.equal(samePurchase(payment, { top_up_paisa: 50_000 }), false);
  assert.equal(samePurchase({ ...payment, purpose: 'PLAN' }, { top_up_paisa: 125_000 }), false);
  assert.equal(itemName(payment, 'en'), 'Shop balance');
  assert.match(resultText(payment, 'en', String).body, /৳1,250 was added/);
  assert.match(resultText(payment, 'bn', String).body, /৳১,২৫০/);
  // "It does not renew" and "a purchase is not refunded" would be wrong words for it.
  assert.match(read('components/fees/BalanceCard.tsx'), /once=\{c\.once\} agree=\{c\.agree\}/);
});

test('staff read it in words, and have a page for it', () => {
  assert.equal(methodName('BALANCE'), 'Shop balance');
  assert.equal(methodKey('BALANCE'), 'mp.balance');
  assert.equal(ONLINE_PURPOSES.BALANCE, 'Shop balance');
  assert.equal(refundEffect({ kind: 'BALANCE', taken_paisa: 10_100, used_paisa: 49_900 }), '৳101 taken out of the balance, ৳499 had already been used');
  assert.match(read('lib/admin-menu.ts'), /'\/payments\/balances'/);
  assert.ok(existsSync(new URL('../app/admin/payments/balances/page.tsx', import.meta.url)));
});

test('the terms of the balance are on no page before their review', () => {
  assert.equal(BALANCE_TEXT_REVIEWED, false);
  const shown = JSON.stringify(termsSections);
  for (const locale of ['en', 'bn']) for (const paragraph of balanceTerms[locale]) assert.ok(!shown.includes(paragraph));
});
