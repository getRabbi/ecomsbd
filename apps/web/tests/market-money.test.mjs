import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  canConfirm,
  canMarkPaid,
  disputeOpen,
  feeChanged,
  moneyBn,
  moneyEn,
  needsAnswer,
  payToLine,
  requestKey,
  statementTone,
  takaToPaisa,
  withdrawalBody,
  withdrawalOf,
} from '../lib/market-money.ts';

/**
 * V5 Phase M4 in the workstation: the money strings, statement actions, the
 * receive line a seller pays to, amounts typed in taka, request keys.
 */

test('every money string has English and Bangla', () => {
  assert.deepEqual(Object.keys(moneyBn).sort(), Object.keys(moneyEn).sort());
  for (const [key, value] of Object.entries(moneyBn)) {
    assert.ok(value.trim(), key);
  }
  for (const state of ['OPEN', 'PAID_MARKED', 'SETTLED', 'OVERDUE', 'DISPUTED']) {
    assert.ok(moneyEn[`money.state.${state}`], state);
  }
  for (const kind of ['ATTRIBUTION', 'COMMISSION_AMOUNT', 'NON_PAYMENT', 'CONTENT_BREACH', 'FRAUD']) {
    assert.ok(moneyEn[`dispute.kind.${kind}`], kind);
  }
});

test('only an unpaid statement takes Mark paid; the creator answers until settled', () => {
  assert.ok(canMarkPaid('OPEN') && canMarkPaid('OVERDUE'));
  assert.ok(!canMarkPaid('PAID_MARKED') && !canMarkPaid('SETTLED') && !canMarkPaid('DISPUTED'));
  assert.ok(canConfirm('PAID_MARKED') && canConfirm('OPEN'));
  assert.ok(!canConfirm('SETTLED') && !canConfirm('DISPUTED'));
  // Q-3: once the seller says it paid, the creator's row opens by itself with Received on it.
  assert.ok(needsAnswer('creator', 'PAID_MARKED'));
  assert.ok(!needsAnswer('seller', 'PAID_MARKED') && !needsAnswer('creator', 'SETTLED'));
  assert.equal(statementTone('OVERDUE'), 'bad');
  assert.equal(statementTone('SETTLED'), 'good');
  assert.ok(disputeOpen('IN_MEDIATION') && !disputeOpen('RESOLVED') && !disputeOpen('WITHDRAWN'));
});

test('the seller pays to one readable line', () => {
  assert.equal(payToLine({ kind: 'BKASH', number: '01700000099' }), 'bKash 01700000099');
  assert.equal(payToLine({ kind: 'NAGAD', number: '01700000098' }), 'Nagad 01700000098');
  assert.equal(
    payToLine({ kind: 'BANK', bank_name: 'City Bank', account_name: 'Rima', account_number: '123456789' }),
    'City Bank · Rima · 123456789',
  );
  assert.equal(payToLine(null), '');
});

test('amounts typed in taka become whole paisa; Bangla digits work', () => {
  assert.equal(takaToPaisa('1,000'), 100_000);
  assert.equal(takaToPaisa('৳ 12.5'), 1_250);
  assert.equal(takaToPaisa('১২০'), 12_000);
  assert.equal(takaToPaisa('0'), null);
  assert.equal(takaToPaisa('-5'), null);
  assert.equal(takaToPaisa('12.345'), null);
});

test('each money action carries its own request key', () => {
  let n = 0;
  const key = requestKey('dep', () => (n += 0.1) % 1);
  assert.match(key, /^dep-[0-9a-f]{16}$/);
  assert.notEqual(requestKey('dep'), requestKey('dep'));
});

test('a withdrawal is sent as it was shown, and a changed fee is shown before it is sent', () => {
  const balance = { available_paisa: 50_020, payout_pending_paisa: 0, owed_paisa: 0, min_payout_paisa: 50_000 };
  // An older API, or no fee: the whole amount.
  const whole = { key: 'pay-1', amount: 50_020, bps: 0, fee: 0, net: 50_020 };
  assert.deepEqual(withdrawalOf(balance, 'pay-1'), whole);
  assert.deepEqual(withdrawalOf({ ...balance, payout_fee_bps: 0, payout_fee_paisa: 0, payout_net_paisa: 50_020 }, 'pay-1'), whole);
  const asked = withdrawalOf({ ...balance, payout_fee_bps: 250, payout_fee_paisa: 1_251, payout_net_paisa: 48_769 }, 'pay-2');
  assert.deepEqual(asked, { key: 'pay-2', amount: 50_020, bps: 250, fee: 1_251, net: 48_769 });
  assert.deepEqual(withdrawalBody(asked), { amount_paisa: 50_020, request_key: 'pay-2', expected_fee_paisa: 1_251 });

  // The same request with the new sums: nothing was saved, so the key stays.
  const answer = { code: 'CONFLICT', details: { reason: 'fee_changed', amount_paisa: 50_020, fee_bps: 500, fee_paisa: 2_501, net_paisa: 47_519 } };
  assert.deepEqual(feeChanged(answer, asked), { key: 'pay-2', amount: 50_020, bps: 500, fee: 2_501, net: 47_519 });
  assert.deepEqual(feeChanged(answer, whole), { key: 'pay-1', amount: 50_020, bps: 500, fee: 2_501, net: 47_519 });
  for (const other of [null, new Error('offline'), { details: null }, { details: { available_paisa: 0 } }]) assert.equal(feeChanged(other, asked), null);
});

test('money pages live in the workspace, never on the public network', () => {
  for (const path of ['app/(app)/(seller)/creators/money/page.tsx', 'app/(app)/(seller)/creators/disputes/page.tsx', 'app/(app)/(studio)/studio/disputes/page.tsx']) {
    const source = readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
    assert.ok(source.startsWith("'use client';"), path);
    assert.ok(!source.includes('network-api'), path);
  }
});
