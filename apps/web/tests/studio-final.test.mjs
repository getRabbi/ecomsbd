import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { formatPaisa } from '../lib/money.ts';
import { balanceOf, feeChanged, takaToPaisa, withdrawalBody } from '../lib/market-money.ts';
import * as chart from '../lib/earnings-chart.ts';
import { plural } from '../lib/plural.ts';
import { hideUntil, SAID, setupLine, showSetup } from '../lib/setup-line.ts';
import { studioFinalBn, studioFinalEn } from '../lib/studio-final-strings.ts';
import { earnTab, parcelOf } from '../lib/studio-home.ts';
import { withdrawBn, withdrawEn } from '../lib/withdraw-strings.ts';
import * as wd from '../lib/withdraw.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const NOW = Date.parse('2026-12-31T06:00:00Z');
const DAY = 86_400_000;
const at = (ms) => new Date(NOW + ms).toISOString();

const balance = (more = {}) => ({
  available_paisa: 846_000,
  payout_pending_paisa: 0,
  owed_paisa: 0,
  min_payout_paisa: 100_000,
  payout_fee_bps: 250,
  cooldown_days: 7,
  state: 'READY',
  paused: false,
  ...more,
});

// ---------------------------------------------------------------- the card

test('each of the eight states has its sentence and its button, in both languages', () => {
  const cases = {
    READY: [{}, 'withdraw', 'withdraw'],
    BELOW_MIN: [{ available_paisa: 64_000 }, 'withdraw', null],
    COOLDOWN: [{ next_payout_at: at(3 * DAY) }, 'opensDays', null],
    IN_PROGRESS: [{ available_paisa: 0 }, 'follow', 'follow'],
    NO_METHOD: [{}, 'addMethod', 'method'],
    METHOD_WAIT: [{ method_ready_at: at(DAY) }, 'opensHours', null],
    FAILED: [{}, 'checkNumber', 'method'],
    NOT_VERIFIED: [{}, 'verify', 'verify'],
  };
  for (const [state, [more, button, act]] of Object.entries(cases)) {
    const view = wd.cardView(balance({ state, ...more }), state !== 'NO_METHOD', NOW);
    assert.deepEqual([view.state, view.line, view.button, view.act], [state, state, button, act]);
    for (const words of [withdrawEn, withdrawBn]) {
      assert.ok(words[`wd.line.${view.line}`], `${state} line`);
      assert.ok(words[`wd.act.${view.button}`], `${state} button`);
    }
    assert.match(withdrawBn[`wd.line.${state}`], /[\u0980-\u09ff]/);
  }
});

test('waiting is counted in days, then hours, and never "0"', () => {
  const wait = (ms) => wd.cardView(balance({ state: 'COOLDOWN', next_payout_at: at(ms) }), true, NOW);
  assert.deepEqual([wait(2.2 * DAY).button, wait(2.2 * DAY).n, wait(2.2 * DAY).strip], ['opensDays', 3, { done: 4, of: 7 }]);
  assert.deepEqual([wait(5 * 3_600_000).button, wait(5 * 3_600_000).n], ['opensHours', 5]);
  assert.deepEqual([wait(1_000).button, wait(1_000).n], ['opensHours', 1]);
  assert.equal(plural('Opens in {n} {n|day|days}', { n: 1 }).includes('days'), false);
});

test('a pause shuts the button and says so; the other states keep their own words', () => {
  const ready = wd.cardView(balance({ paused: true }), true, NOW);
  assert.deepEqual([ready.line, ready.act], ['paused', null]);
  assert.ok(withdrawEn['wd.line.paused'] && withdrawBn['wd.line.paused']);
  const failed = wd.cardView(balance({ state: 'FAILED', paused: true }), true, NOW);
  assert.equal(failed.again, false);
  assert.equal(wd.cardView(balance({ state: 'FAILED' }), true, NOW).again, true);
  assert.equal(wd.cardView(balance({ state: 'FAILED', available_paisa: 5_000 }), true, NOW).again, false);
});

test('an older API without a state still gets the right button', () => {
  assert.equal(wd.stateOf(balance({ state: undefined }), true), 'READY');
  assert.equal(wd.stateOf(balance({ state: undefined }), false), 'NO_METHOD');
  assert.equal(wd.stateOf(balance({ state: undefined, available_paisa: 99_999 }), true), 'BELOW_MIN');
  assert.equal(wd.stateOf(balance({ state: undefined, available_paisa: 0, min_payout_paisa: 0 }), true), 'BELOW_MIN');
});

test('shops that pay straight: what is due, never a withdraw button', () => {
  const card = src('components/studio/MoneyCard.tsx');
  const due = card.slice(card.indexOf('function DueCard'));
  assert.match(card, /if \(!balance\) return due;/);
  assert.match(due, /se\.seePayments/);
  assert.doesNotMatch(due, /onWithdraw|wd\.act|wd\.line/);
  assert.match(src('app/(app)/(studio)/studio/earnings/page.tsx'), /params\.get\('withdraw'\) && balance \?/);
});

// ---------------------------------------------------------------- amounts

test('an amount in Bangla digits, with separators, or half typed', () => {
  assert.equal(wd.cleanAmount('৮,৪৬০'), '8460');
  assert.equal(wd.cleanAmount('৳ 1,000.505'), '1000.50');
  assert.equal(wd.cleanAmount('007'), '7');
  assert.equal(wd.cleanAmount('.5'), '0.5');
  assert.equal(wd.cleanAmount('12a3'), '123');
  assert.equal(wd.cleanAmount(''), '');
  assert.equal(takaToPaisa(wd.cleanAmount('৮৪৬০.৫')), 846_050);
  assert.equal(takaToPaisa(wd.cleanAmount('')), null);
  assert.equal(wd.amountText(846_050), '8460.50');
  assert.equal(wd.amountText(846_000), '8460');
  for (const paisa of [1, 99, 100, 846_050, 100_000]) assert.equal(takaToPaisa(wd.amountText(paisa)), paisa);
});

test('too little, too much, nothing; quick picks only where they can be taken', () => {
  const b = balance();
  assert.deepEqual([null, 99_999, 100_000, 846_000, 846_001].map((p) => wd.checkAmount(p, b)), ['empty', 'low', 'ok', 'ok', 'high']);
  assert.deepEqual(wd.quickPicks(b).map((p) => p.paisa), [100_000, 500_000, 846_000]);
  assert.deepEqual(wd.quickPicks(balance({ available_paisa: 100_000 })).map((p) => p.paisa), [100_000]);
  assert.deepEqual(wd.quickPicks(balance({ min_payout_paisa: 200_000 })).map((p) => p.paisa), [500_000, 846_000]);
});

test('the fee is the API\'s own: half up, in whole paisa', () => {
  // The same rows as `fee_of` in backend/app/fees/quote.py answers.
  assert.deepEqual([[846_000, 250], [1, 5_000], [1, 4_999], [100_020, 250], [100_019, 250], [0, 250], [500, 0]].map(([a, b]) => wd.feeOf(a, b)), [21_150, 1, 0, 2_501, 2_500, 0, 0]);
  assert.equal(formatPaisa(846_000 - wd.feeOf(846_000, 250), {}), '৳8,248.50');
});

test('the panel sends the fee it showed; another fee shows new sums and sends nothing', () => {
  const asked = wd.withdrawalFor(500_000, 250, 'pay-1');
  assert.deepEqual(withdrawalBody(asked), { amount_paisa: 500_000, request_key: 'pay-1', expected_fee_paisa: 12_500 });
  const fresh = feeChanged({ details: { reason: 'fee_changed', fee_bps: 300, fee_paisa: 15_000 } }, asked);
  assert.deepEqual([fresh.bps, fresh.fee, fresh.net], [300, 15_000, 485_000]);
  // The panel works the new sums out from the new rate: they must be the answer's own.
  assert.equal(wd.withdrawalFor(asked.amount, fresh.bps, '').fee, fresh.fee);
  const panel = src('components/studio/WithdrawPanel.tsx');
  assert.match(panel, /withdrawalBody\(next\)/);
  assert.match(panel, /<dd>\{money\(asked\.fee\)\}<\/dd>/);
  assert.match(panel, /setBps\(fresh\.bps\);\s+setChanged\(true\);\s+\} else setError/);
  assert.match(panel, /same \? tried\.key : requestKey\('pay'\)/);
});

// ---------------------------------------------------------------- the list

const op = (more = {}) => ({ id: 'a', kind: 'PAYOUT', status: 'PROCESSING', amount_paisa: 846_000, fee_paisa: 21_150, net_paisa: 824_850, fee_bps: 250, created_at: '2026-12-31T06:45:00Z', completed_at: null, destination: 'Bkash 01700••••98', trx_ref: null, note: null, redirect_url: null, failure_reason: null, ...more });

test('where a withdrawal is, with only the times that are known', () => {
  const states = (o) => wd.trackSteps(op(o)).map((s) => s.state).join(' ');
  assert.equal(states({ status: 'REQUESTED' }), 'done now next next');
  assert.equal(states({}), 'done done now next');
  assert.equal(states({ status: 'SUCCEEDED' }), 'done done done done');
  assert.equal(states({ status: 'FAILED' }), 'done done failed next');
  const sent = wd.trackSteps(op({ status: 'SUCCEEDED', completed_at: '2026-12-31T08:10:00Z' }));
  assert.deepEqual(sent.map((s) => s.at), ['2026-12-31T06:45:00Z', null, null, '2026-12-31T08:10:00Z']);
});

test('a failed withdrawal took no fee and brought nothing', () => {
  assert.deepEqual(wd.sumsOf(op({ status: 'FAILED' })), { fee: 0, net: 0 });
  assert.deepEqual(wd.sumsOf(op()), { fee: 21_150, net: 824_850 });
  const { all, open } = wd.withdrawalsOf([op({ id: 'd', kind: 'DEPOSIT' }), op({ id: 'b', status: 'SUCCEEDED' }), op()]);
  assert.deepEqual([all.map((o) => o.id), open.id], [['b', 'a'], 'a']);
});

test('the CSV: plain sums, quoted text, and nothing a spreadsheet would run', () => {
  const text = wd.withdrawalsCsv([op({ status: 'SUCCEEDED', trx_ref: '=1+1' }), op({ status: 'FAILED', note: 'Wrong, number' })], ['Date', 'Amount', 'Fee', 'Net', 'Status', 'Note', 'To'], (o) => o.status);
  const lines = text.trimEnd().split('\r\n');
  assert.equal(lines[0], '\ufeffDate,Amount,Fee,Net,Status,Note,To');
  assert.equal(lines[1], "2026-12-31,8460,211.50,8248.50,SUCCEEDED,'=1+1,Bkash 01700••••98");
  assert.equal(lines[2], '2026-12-31,8460,0,0,FAILED,"Wrong, number",Bkash 01700••••98');
});

test('the method in the words people use', () => {
  assert.equal(wd.methodText('Bkash 01700••••98', 'en'), 'bKash 01700••••98');
  assert.equal(wd.methodText('Bkash 01700••••98', 'bn'), 'বিকাশ ০১৭০০••••৯৮');
  assert.equal(wd.methodText('Nagad 01800••••11', 'en'), 'Nagad 01800••••11');
  assert.equal(wd.methodText('City Bank ••1234', 'en'), 'City Bank ••1234');
  assert.equal(wd.methodText(null, 'en'), null);
});

// ---------------------------------------------------------------- chart

const point = (date, campaign, commission, orders = 0) => ({ date, until: date, campaign_paisa: campaign, commission_paisa: commission, orders });
const BOX = { left: 50, right: 690, top: 14, bottom: 326 };

test('chart: nothing, one point, a day without money, and one large day', () => {
  assert.deepEqual(chart.running([]), []);
  assert.equal(chart.linePath([]), '');
  assert.deepEqual(chart.labelled(0, 6), []);
  assert.equal(chart.lineX(0, 1, BOX), 370);
  assert.equal(chart.nearest(9_999, 1, BOX, 'line'), 0);
  const days = [point('2026-12-29', 0, 15_000, 1), point('2026-12-30', 0, 0), point('2026-12-31', 600_000, 15_000, 1)];
  assert.deepEqual(chart.running(days), [15_000, 15_000, 630_000]);
  assert.deepEqual(chart.barParts(days[1], 1_000_000, BOX), []);
  // The small day beside the large one is still two pixels high, and nothing leaves the chart.
  const { top } = chart.scaleOf(615_000);
  assert.ok(chart.barParts(days[0], top, BOX)[0].height >= 2);
  const parts = chart.barParts(days[2], top, BOX);
  assert.deepEqual(parts.map((p) => p.kind), ['campaign', 'commission']);
  assert.ok(parts[1].y >= BOX.top && parts[1].y + parts[1].height <= parts[0].y - 2 + 0.01);
  assert.equal(chart.barParts(point('2026-12-31', -5_000, 0), top, BOX).length, 0);
});

test('chart: a readable scale, never more than four steps, never under the largest day', () => {
  for (const paisa of [1, 900, 45_000, 123_456, 1_833_600, 99_999_999, 5_000_000_000]) {
    const { top, ticks } = chart.scaleOf(paisa);
    assert.ok(top >= paisa, String(paisa));
    assert.ok(ticks.length >= 2 && ticks.length <= 5, String(paisa));
    assert.equal(ticks[0], 0);
    assert.equal(ticks.at(-1), top);
    assert.ok(ticks.every(Number.isInteger));
  }
  assert.deepEqual(chart.scaleOf(1_833_600).ticks.map((p) => p / 100), [0, 5_000, 10_000, 15_000, 20_000]);
  assert.deepEqual([250_000, 1_000_000, 1_250_000, 12_500_000].map((p) => Object.values(chart.axisNumber(p)).join('')), ['2,500', '10k', '12.5k', '1.25l']);
});

test('chart: the date under the pointer, and which dates get a label', () => {
  assert.deepEqual([chart.nearest(0, 30, BOX, 'line'), chart.nearest(690, 30, BOX, 'line'), chart.nearest(9_999, 30, BOX, 'bars')], [0, 29, 29]);
  for (let i = 0; i < 30; i += 1) {
    assert.equal(chart.nearest(chart.lineX(i, 30, BOX), 30, BOX, 'line'), i);
    assert.equal(chart.nearest(chart.barX(i, 30, BOX), 30, BOX, 'bars'), i);
  }
  const labels = chart.labelled(30, 6);
  assert.deepEqual([labels.length, labels[0], labels.at(-1)], [6, 0, 29]);
  assert.deepEqual(chart.labelled(3, 6), [0, 1, 2]);
});

test('the change, the split and the shares', () => {
  const totals = (a, b) => ({ campaign_paisa: a, commission_paisa: b, total_paisa: a + b, orders: 0 });
  assert.equal(chart.changeOf({ totals: totals(0, 1_833_600), previous: { totals: totals(0, 1_465_400) } }), 25);
  assert.equal(chart.changeOf({ totals: totals(0, 5), previous: null }), null);
  assert.equal(chart.changeOf({ totals: totals(0, 5), previous: { totals: totals(0, 0) } }), null);
  assert.deepEqual(chart.splitOf(totals(1_050_000, 783_600)), { campaign: 57, commission: 43 });
  assert.deepEqual(chart.splitOf(totals(999_999, 1)), { campaign: 99, commission: 1 });
  assert.equal(chart.splitOf(totals(0, 0)), null);
  assert.deepEqual([chart.shareText(63, 1_240), chart.shareText(48, 63), chart.shareText(3, 0), chart.shareText(3, null)], ['5.1%', '76%', null, null]);
});

test('what is free next: one line per day in Dhaka, soonest first', () => {
  const rows = [
    { hold_until: '2027-01-03T10:00:00Z', amount_paisa: 100 },
    { hold_until: '2027-01-01T19:00:00Z', amount_paisa: 50 }, // 2 January in Dhaka
    { hold_until: '2027-01-02T05:00:00Z', amount_paisa: 25 },
  ];
  assert.deepEqual(chart.releaseDays(rows).map((d) => [d.count, d.amount_paisa]), [[2, 75], [1, 100]]);
});

// ---------------------------------------------------------------- the setup line

const step = (key, gain, done = false, more = {}) => ({ key, gain, done, href: `/${key}`, locked: false, waiting: false, ...more });

test('setup line: the first open step leads, three small ones follow, a locked one never leads', () => {
  const steps = [step('channel', 20), step('payout_method', 10), step('blue_tick', 15, false, { locked: true }), step('photo', 10, true), step('intro_video', 5), step('videos', 5)];
  const line = setupLine({ score: 50, steps });
  assert.deepEqual([line.kind, line.main.key, line.left], ['todo', 'channel', 5]);
  assert.deepEqual(line.small.map((s) => s.key), ['payout_method', 'blue_tick', 'intro_video']);
  assert.equal(setupLine({ score: 85, steps: [step('blue_tick', 15, false, { locked: true, waiting: true })] }).kind, 'waiting');
  assert.equal(setupLine({ score: 100, steps: [step('photo', 10, true)] }).kind, 'complete');
  assert.equal(setupLine({ score: 100, steps: [step('photo', 10, true)] }, true).main.key, 'basics');
});

test('setup line: hidden for 7 days, back early for a change, complete said once', () => {
  const todo = setupLine({ score: 50, steps: [step('channel', 20)] });
  const done = setupLine({ score: 100, steps: [] });
  const until = hideUntil(NOW);
  assert.equal(showSetup(todo, null, false, NOW), true);
  assert.equal(showSetup(todo, until, false, NOW + 7 * DAY - 1), false);
  assert.equal(showSetup(todo, until, false, NOW + 7 * DAY), true);
  assert.equal(showSetup(todo, until, true, NOW), true);
  assert.equal(showSetup(done, null, false, NOW), true);
  assert.equal(showSetup(done, SAID, false, NOW), false);
  // Something is open again (a new kind of step): the line is back.
  assert.equal(showSetup(todo, SAID, false, NOW), true);
});

test('setup line: every step of the API has its words and its button, in both languages', () => {
  const service = readFileSync(new URL('../../../backend/app/network/service.py', import.meta.url), 'utf8');
  const listed = service.slice(service.indexOf('SETUP_STEPS'), service.indexOf('async def setup_view'));
  const keys = [...listed.matchAll(/\("([a-z_]+)", \d+, "/g)].map((m) => m[1]);
  assert.equal(keys.length, 10);
  for (const words of [studioFinalEn, studioFinalBn]) {
    for (const key of keys) for (const part of ['line', 'go', 'short']) assert.ok(words[`su.${part}.${key}`], `su.${part}.${key}`);
    assert.ok(words['su.line.basics'] && words['su.go.basics']);
  }
});

// ---------------------------------------------------------------- words, tabs, page

test('every word exists in both languages, with the same places to fill in', () => {
  const slots = (text) => [...new Set([...text.matchAll(/\{(\w+)(?:\|[^}]*)?\}/g)].map((m) => m[1]))].sort().join();
  for (const [en, bn] of [[withdrawEn, withdrawBn], [studioFinalEn, studioFinalBn]]) {
    assert.deepEqual(Object.keys(bn).sort(), Object.keys(en).sort());
    for (const key of Object.keys(en)) assert.equal(slots(bn[key]), slots(en[key]), key);
  }
});

test('old links keep working: ?step= is the orders, a commission is its dispute', () => {
  const tab = (query) => earnTab(new URLSearchParams(query));
  assert.deepEqual(['', 'step=hold', 'step=nope', 'tab=statements', 'tab=nope', 'commission=x', 'tab=claims&commission=x'].map(tab), ['overview', 'links', 'overview', 'statements', 'overview', 'claims', 'claims']);
  assert.match(src('app/(app)/(studio)/studio/disputes/page.tsx'), /\/studio\/earnings\?tab=claims/);
});

test('parcels in the groups of the API', () => {
  assert.deepEqual(['DELIVERED', 'PARTIAL_DELIVERED', 'RETURNING', 'CANCELLED', 'LOST', 'IN_TRANSIT', 'BOOKED', null].map(parcelOf), ['delivered', 'delivered', 'returned', 'cancelled', 'lost', 'courier', 'waiting', 'waiting']);
  for (const kind of ['delivered', 'returned', 'cancelled', 'lost', 'courier', 'waiting']) assert.ok(studioFinalBn[`se.p.${kind}`], kind);
});

test('all three apps are phones under 768 px and fold under 1024', () => {
  const shell = src('components/shell.tsx');
  assert.match(shell, /const narrow = useMediaQuery\('\(max-width: 767px\)'\)/);
  assert.match(shell, /const medium = useMediaQuery\('\(max-width: 1023px\)'\)/);
  // No shop loads the balance, and none is asked for while shops pay straight.
  assert.match(shell, /studio && !narrow && me\?\.market_escrow \? <BalanceChip \/>/);
  // The chart and the panel are the browser's own: no chart library, one dialog.
  assert.match(src('components/studio/SidePanel.tsx'), /from '@\/components\/market-v2\/Modal'/);
});

test('the balance is shown once withdrawals are open, and hides nothing that shops owe', () => {
  const held = { available_paisa: 0, payout_pending_paisa: 0, owed_paisa: 0, min_payout_paisa: 100_000 };
  assert.equal(balanceOf({ settlement_mode: 'DIRECT', balance: held }), null);
  assert.equal(balanceOf({ settlement_mode: 'DIRECT', withdrawals_open: true, balance: held }), held);
  assert.equal(balanceOf({ settlement_mode: 'ESCROW', withdrawals_open: false, balance: held }), held, 'their money is shown also while nothing can be sent');
  assert.equal(balanceOf(null), null);
  // A card of what shops owe stands beside it whenever shops owe something.
  assert.match(src('components/studio/MoneyCard.tsx'), /!own \|\| owedByShops\(earnings\)\.count > 0 \? <DueCard/);
  // A zero in the top bar is not for somebody whose shops all pay straight.
  assert.match(src('components/studio/BalanceChip.tsx'), /mode !== 'ESCROW'\) return null/);
});
