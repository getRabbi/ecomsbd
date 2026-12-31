import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { inDigits } from '../lib/digits.ts';
import { formatPaisa } from '../lib/money.ts';
import { planAdvice } from '../lib/plans.ts';
import { plural } from '../lib/plural.ts';
import { scaleFor, soFar } from '../lib/seller-chart.ts';
import { findChats, openChat, QUICK, quickFor } from '../lib/seller-chat.ts';
import { byHand, ordersCsv, placeOf, rangeOf, stepOf, STEPS } from '../lib/seller-orders.ts';
import { blockedBy, blockWords, nextToPay, PAY_STATES, payState, paymentsCsv, payTab, payWords, phoneText, trxNote, trxOk, trxText } from '../lib/seller-pay.ts';
import { sellerBn, sellerEn } from '../lib/seller-strings.ts';

/** Seller app final, S6: payments to creators, orders, the plan and the chats. */
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

/** `t()` of the app, on the seller's own words. */
const translate = (locale, key, vars = {}) =>
  Object.entries(vars).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, typeof value === 'number' ? inDigits(value, locale) : value), plural((locale === 'bn' ? sellerBn : sellerEn)[key], vars));

const say = (locale) => ({
  t: (key, vars) => translate(locale, key, vars),
  money: (paisa) => formatPaisa(paisa, { locale }),
  day: (iso) => inDigits(iso.slice(8, 10), locale),
  name: (row) => row.creator.name,
});
const row = (more = {}, creator = {}) => ({
  kind: 'WEEK',
  id: 'a',
  hire_id: null,
  title: null,
  part: null,
  orders: 2,
  creator: { name: 'Nodi', handle: 'nodi', avatar_url: null, pay_to_kind: 'BKASH', pay_to_masked: '018*****412', ...creator },
  gross_paisa: 60_000,
  credit_paisa: 0,
  taken_off_paisa: 0,
  amount_paisa: 60_000,
  state: 'DUE',
  due_at: '2027-01-08T06:00:00Z',
  days_late: 0,
  trx_ref: null,
  sent_at: null,
  check_until: null,
  confirmed_at: null,
  auto_confirmed: false,
  refused: false,
  dispute_id: null,
  answer_by: null,
  proof_url: null,
  ...more,
});

test('all nine states say who, what and when, in EN and BN', () => {
  const rows = {
    due: row(),
    late: row({ days_late: 3 }),
    sent: row({ state: 'SENT', check_until: '2027-01-09T06:00:00Z' }),
    got: row({ state: 'GOT', confirmed_at: '2027-01-07T06:00:00Z' }),
    refused: row({ state: 'REFUSED', refused: true, answer_by: '2027-01-06T06:00:00Z' }),
    nonumber: row({}, { pay_to_kind: null }),
    cameback: row({ taken_off_paisa: 12_000, amount_paisa: 48_000 }),
  };
  for (const [state, one] of Object.entries(rows)) {
    assert.equal(payState(one), state);
    for (const locale of ['en', 'bn']) {
      const words = payWords(one, say(locale));
      for (const text of [words.title, words.line]) {
        assert.ok(text && !/[{}]/.test(text) && !text.includes('s.pay.'), `${state} ${locale}: ${text}`);
        if (locale === 'bn') assert.doesNotMatch(text, /[0-9]/, `${state}: Bangla digits`);
      }
    }
  }
  // The page's own two: nothing to pay, and money ecomsbd holds.
  for (const state of ['none', 'held']) for (const key of [`s.pay.is.${state}`, `s.pay.on.${state}`]) assert.ok(sellerEn[key] && sellerBn[key], key);
  assert.deepEqual(new Set([...Object.keys(rows), 'none', 'held']), new Set(PAY_STATES));
  assert.match(payWords(rows.late, say('en')).line, /3 days late\. New creators cannot join/);
  assert.match(payWords(rows.late, say('bn')).line, /৩ দিন দেরি/);
  assert.match(payWords(rows.cameback, say('en')).line, /৳600 minus ৳120/);
  assert.match(payWords(rows.cameback, say('bn')).line, /৳৬০০ থেকে ৳১২০/);
});

test('a job payment does not stop new creators, waits for a yes, and is paid again when it did not come', () => {
  const part = { kind: 'JOB', title: 'A reel', part: 'FINAL', orders: 0 };
  assert.doesNotMatch(payWords(row({ ...part, days_late: 2 }), say('en')).line, /New creators/);
  assert.equal(payWords(row({ ...part, state: 'SENT' }), say('en')).line, sellerEn['s.pay.on.sentJob'].replace('{name}', 'Nodi'));
  const again = row({ ...part, refused: true });
  assert.equal(payState(again), 'refused');
  assert.match(payWords(again, say('en')).line, /pay it again/);
  assert.match(payWords(row({ state: 'GOT', auto_confirmed: true, confirmed_at: '2027-01-07T06:00:00Z' }), say('en')).line, /No answer in 7 days/);
});

test('D18: the block says why it is there, and paying the last late one lifts it', () => {
  const late = row({ id: 'late', days_late: 3 });
  const other = row({ id: 'other', days_late: 1, amount_paisa: 40_000 }, { name: 'Rima' });
  const bill = { id: 'b', month: '2026-11-01', amount_paisa: 75_000, state: 'OPEN', due_at: '2026-12-16T06:00:00Z', days_late: 16 };
  assert.equal(blockedBy({ to_pay: [row()], fee_invoice: null }), null);
  assert.equal(blockedBy({ to_pay: [row({ kind: 'JOB', days_late: 9 })], fee_invoice: { ...bill, days_late: 0 } }), null);
  const words = (data, without, locale = 'en') => blockWords(blockedBy(data, without), say(locale));
  assert.equal(words({ to_pay: [late], fee_invoice: null }), 'New creators cannot join your products until Nodi’s ৳600 is paid.');
  assert.match(words({ to_pay: [late, other], fee_invoice: null }), /the 2 late payments, ৳1,000, are paid\.$/);
  assert.match(words({ to_pay: [], fee_invoice: bill }), /until the ecomsbd bill of ৳750 is paid\.$/);
  assert.match(words({ to_pay: [late], fee_invoice: bill }), /Nodi’s ৳600 is paid and the ecomsbd bill of ৳750 is paid\.$/);
  assert.doesNotMatch(words({ to_pay: [late, other], fee_invoice: bill }, undefined, 'bn'), /[0-9{}]/);
  // As it stands once that payment is sent.
  assert.equal(blockedBy({ to_pay: [late], fee_invoice: null }, 'late'), null);
  assert.equal(blockedBy({ to_pay: [late, other], fee_invoice: null }, 'late').paisa, 40_000);
  assert.equal(nextToPay([late, row({ id: 'x' }, { pay_to_kind: null }), other], 'late').id, 'other');
  assert.equal(nextToPay([late], 'late'), null);
});

test('D17: the TrxID by method, typed in Bangla or pasted with spaces', () => {
  assert.equal(trxText('BKASH', ' ৯hk4 t7q2lm '), '9HK4T7Q2LM');
  assert.equal(trxText('BANK', 'ft-2701 0055'), 'FT-27010055');
  for (const method of ['BKASH', 'NAGAD']) {
    assert.ok(trxOk(method, '9HK4T7Q2') && trxOk(method, '9HK4T7Q2LM12'));
    assert.ok(!trxOk(method, '9HK4T7Q') && !trxOk(method, 'FT-27010055'));
    assert.deepEqual(['', '9HK4', '9HK4T7Q2LM'].map((text) => trxNote(method, text)), ['hint', 'wrong', 'ok']);
  }
  assert.ok(trxOk('BANK', 'FT-27010055') && !trxOk('BANK', 'FT'));
  assert.equal(trxNote('BANK', 'FT'), 'wrongBank');
  assert.ok(trxOk('CASH', ''));
  assert.equal(phoneText('01800000412'), '01800 000 412');
  assert.equal(phoneText('1234-5678'), '1234-5678');
});

test('old links to the money page open the right tab, and the full number is only in the panel', () => {
  assert.deepEqual([null, 'history', 'fees', 'disputes', 'bills', 'x'].map(payTab), ['due', 'sent', 'bills', 'problems', 'bills', 'due']);
  const page = src('components/seller/money/SellerMoney.tsx');
  assert.doesNotMatch(page, /pay_to\.number|pay_to\?\.number/);
  assert.match(src('app/(app)/(seller)/creators/money/page.tsx'), /SellerMoney/);
  // One form for a weekly payment and a job.
  assert.match(src('components/seller/work/JobPage.tsx'), /<PayForm/);
});

test('the paid list as a file: plain numbers, and a formula stays text', () => {
  const file = paymentsCsv([row({ state: 'SENT', sent_at: '2027-01-02T20:00:00Z', trx_ref: 'bKash 9HK4T7Q2LM' }, { name: '=HYPERLINK("x")' })], ['Day', 'Creator', 'For', 'TrxID', 'Taka', 'State'], { what: () => 'Orders, week', state: () => 'Sent' });
  const [, line] = file.split('\r\n');
  assert.ok(file.startsWith('\ufeff'));
  assert.ok(line.startsWith('2027-01-03,'), 'the Dhaka day');
  assert.doesNotMatch(line, /,"?=HYPERLINK/);
  assert.match(line, /9HK4T7Q2LM/);
});

test('orders from creators: the address, the place, a parcel by hand, the file', () => {
  assert.deepEqual([stepOf('ship'), stepOf('nope'), rangeOf(null), rangeOf('all')], ['ship', null, '30', 'all']);
  for (const step of STEPS) assert.ok(sellerEn[`s.ord.is.${step}`] && sellerBn[`s.ord.is.${step}`], step);
  assert.equal(placeOf({ area: 'Dhaka', district: 'Dhaka' }), 'Dhaka');
  assert.equal(placeOf({ area: 'Mirpur', district: 'Dhaka' }), 'Mirpur, Dhaka');
  assert.ok(byHand({ step: 'way', courier: 'manual' }) && !byHand({ step: 'way', courier: 'pathao' }));
  const order = { order_number: 'A-1', created_at: '2027-01-02T20:00:00Z', buyer: 'Mim', phone_masked: '017*****012', area: 'Mirpur', district: 'Dhaka', product: 'Mug', quantity: 2, more: 1, creator: { name: 'Nodi' }, price_paisa: 125_000, commission_paisa: null };
  const [, line] = ordersCsv([order], ['No'], () => 'To ship').split('\r\n');
  assert.match(line, /^A-1,2027-01-03,Mim,017\*{5}012,"Mirpur, Dhaka",Mug x2 \+1,Nodi,1250(\.00)?,,To ship$/);
});

test('D19: the cheapest plan at ৳0, ৳6,237, ৳6,238, ৳50,000 and ৳50,001 a month', () => {
  const plans = JSON.parse(src('tests/fixtures/price-body-plans.json')).plans;
  const at = (taka) => planAdvice(plans, taka * 100);
  assert.deepEqual([0, 6_237, 6_238, 50_000, 50_001].map((taka) => at(taka).best.code), ['free', 'free', 'starter', 'starter', 'pro']);
  assert.deepEqual([at(0).saves, at(0).next.plan.code, at(0).next.from], [null, 'starter', 623_800]);
  assert.ok(at(6_238).saves.paisa > 0 && at(6_238).saves.than.code === 'free');
  assert.deepEqual([at(50_000).next.plan.code, at(50_001).next], ['pro', null]);
  // Nobody is moved by the slider: the page only pays or starts free days on a click.
  const page = src('components/seller/plan/SellerPlan.tsx');
  assert.equal(page.match(/api\.post\(/g).length, 1);
  assert.match(page, /billing\/plans\/trial/);
});

test('the chats: the right one opens, short answers fit the work, both languages have them', () => {
  const chat = (id, handle, name, body = null) => ({ id, subject: null, listing: { title_en: 'Mug', title_bn: null }, counterpart: { name, handle }, last_message: body ? { body } : null });
  const rows = [chat('1', 'nodi', 'Nodi'), chat('2', 'rima', 'Rima', 'See you Sunday'), chat('3', 'nodi', 'Nodi')];
  assert.deepEqual([openChat(rows, '9', 'nodi'), openChat(rows, null, '@NODI'), openChat(rows, null, 'none'), openChat(rows, null, null)], ['9', '1', null, null]);
  assert.deepEqual([findChats(rows, ' sunday ').length, findChats(rows, '@rima').length, findChats(rows, '').length, findChats(rows, 'zzz').length], [1, 1, 3, 0]);
  assert.deepEqual([quickFor({ line: 'review', at: 2 }, true), quickFor({ line: 'draft', at: 1 }, true), quickFor({ line: 'done', at: 5 }, true), quickFor(null, false)], ['watch', 'making', 'sells', 'new']);
  for (const [set, count] of Object.entries(QUICK)) for (let n = 1; n <= count; n += 1) assert.ok(sellerEn[`s.msg.q.${set}${n}`] && sellerBn[`s.msg.q.${set}${n}`], `${set}${n}`);
});

test('the chart: an empty list, one point and a zero day draw without a gap', () => {
  assert.deepEqual(soFar([]), []);
  assert.deepEqual(soFar([1, 0, 2]), [1, 1, 3]);
  for (const unit of ['count', 'money']) {
    for (const most of [0, 1, 5, 9, 123_456]) {
      const { top, ticks } = scaleFor(most, unit);
      assert.ok(top > 0 && top >= most && ticks[0] === 0 && ticks.at(-1) === top && ticks.length <= 6, `${unit} ${most}`);
    }
  }
});
