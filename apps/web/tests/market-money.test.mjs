import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  canConfirm,
  canMarkPaid,
  disputeOpen,
  moneyBn,
  moneyEn,
  needsAnswer,
  payToLine,
  requestKey,
  statementTone,
  takaToPaisa,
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

test('money pages live in the workspace, never on the public network', () => {
  for (const path of ['app/(app)/(seller)/creators/money/page.tsx', 'app/(app)/(seller)/creators/disputes/page.tsx', 'app/(app)/(studio)/studio/disputes/page.tsx']) {
    const source = readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
    assert.ok(source.startsWith("'use client';"), path);
    assert.ok(!source.includes('network-api'), path);
  }
});
