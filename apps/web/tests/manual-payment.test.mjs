import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import {
  cleanTrx,
  formatTaka,
  isBdMobile,
  isTrx,
  manualPaymentBn,
  manualPaymentEn,
  refusalKey,
  stateKey,
} from '../lib/manual-payment.ts';

test('every bKash / Nagad payment string has Bangla', () => {
  assert.deepEqual(Object.keys(manualPaymentBn).sort(), Object.keys(manualPaymentEn).sort());
  for (const [key, value] of Object.entries(manualPaymentBn)) {
    assert.ok(value.trim().length > 0, key);
  }
  for (const state of ['SUBMITTED', 'APPROVED', 'REJECTED']) {
    assert.ok(stateKey(state) in manualPaymentEn, state);
  }
});

test('an amount is shown from integer paisa', () => {
  assert.equal(formatTaka(59700), '৳597');
  assert.equal(formatTaka(478800), '৳4,788');
  assert.equal(formatTaka(125050), '৳1,250.50');
});

test('the TrxID and payer number are checked the way the server checks them', () => {
  assert.equal(cleanTrx(' 8n7a 6d5c-4b '), '8N7A6D5C4B');
  assert.equal(cleanTrx('৮N৭A৬D৫C৪B'), '8N7A6D5C4B');
  assert.ok(isTrx('8N7A6D5C4B') && !isTrx('12345') && !isTrx('AB$#12') && !isTrx('A'.repeat(21)));
  assert.ok(isBdMobile('01700000077') && isBdMobile('+8801700000077') && !isBdMobile('0123456789'));
});

test('refusals read as plain copy', () => {
  assert.equal(refusalKey({ code: 'TRX_ID_ALREADY_USED' }), 'mp.errUsed');
  assert.equal(refusalKey({ code: 'TRX_ID_INVALID' }), 'mp.errTrx');
  assert.equal(refusalKey({ code: 'MANUAL_PAYMENT_UNAVAILABLE', reason: 'CHANNEL' }), 'mp.errUnavailable');
  assert.equal(refusalKey(null), null);
});

test('packs: the server says whether they are on sale, and only the owner asks', async () => {
  const page = await readFile(new URL('../app/(app)/(shared)/workstation/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /permissions && owner \? '\/billing\/packs' : null/);
  assert.match(page, /const owner = can\('billing\.manage'\)/);
  assert.match(page, /<PackShop /);
  const shop = await readFile(new URL('../components/fees/PackShop.tsx', import.meta.url), 'utf8');
  assert.match(shop, /const online = data\.online\?\.available \? data\.online : null;\s*if \(\(!data\.available && !online\) \|\| !pack\)/);
  assert.match(shop, /pack_code: code, method, payer_number: payer\.trim\(\), trx_id: cleanTrx\(trx\)/);
  assert.equal((shop.match(/api\.post/g) ?? []).length, 1);
});
