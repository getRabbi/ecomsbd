import assert from 'node:assert/strict';
import test from 'node:test';

import { copy, fill, money, number } from '../lib/network.ts';
import { asciiDigits, readCount, readHundredths, readWhole, writeHundredths } from '../lib/numbers.ts';
import { orderBody, orderQuantity } from '../lib/order-form.ts';
import { landingForm } from '../lib/visitor.ts';

/** QA-01, QA-05, QA-06: numbers people type are read whole and exactly, or refused. */

const form = { name: ' Rahim ', phone: '01712345678', address: 'House 1, Road 2', district: 'Dhaka', quantity: '1', note: '', website: '' };
const body = (quantity) => orderBody({ ...form, quantity }, 'abc1234');

test('QA-01: a Bangla or English quantity goes out exactly as typed', () => {
  for (const [typed, sent] of [['৩', 3], ['3', 3], [' 3 ', 3], ['1', 1], ['১', 1], ['20', 20], ['২০', 20], ['1৯', 19]]) {
    assert.equal(orderQuantity(typed), sent, typed);
    // What the page's route forwards to the API is the same number.
    assert.deepEqual(landingForm(JSON.parse(JSON.stringify(body(typed)))).items, [{ quantity: sent }], typed);
  }
  assert.equal(body('৩').name, 'Rahim');
  assert.equal(body('৩').link_code, 'abc1234');
});

test('QA-01: a quantity the form cannot take makes no request body at all', () => {
  for (const typed of ['', ' ', '0', '০', '-1', '-৩', '+3', '1.5', '১.৫', '21', '২১', '3 pcs', '1e1', '0x3', '1,0', '৩টি', 'x', '٣', '999999999999999999999']) {
    assert.equal(orderQuantity(typed), null, JSON.stringify(typed));
    assert.equal(body(typed), null, JSON.stringify(typed));
  }
});

test('QA-01: the summary and the error are written in both languages', () => {
  const summary = (locale, qty) =>
    fill(copy[locale].orderSummary, { qty: number(qty, locale), price: money(100_050, locale), total: money(100_050 * qty, locale) });
  assert.match(summary('en', 3), /^3 × ৳1,000\.50 = ৳3,001\.50/);
  assert.match(summary('bn', 3), /^৩ × ৳১,০০০\.৫০ = ৳৩,০০১\.৫০/);
  assert.match(fill(copy.en.orderQtyWrong, { min: '1', max: '20' }), /1 to 20/);
  assert.match(fill(copy.bn.orderQtyWrong, { min: '১', max: '২০' }), /১ থেকে ২০/);
});

test('whole numbers: grouping is checked before the commas go', () => {
  for (const [typed, value] of [['2200', 2200], ['২২০০', 2200], ['2,200', 2200], ['২,২০০', 2200], ['1,00,000', 100_000], ['100,000', 100_000], ['12,34,567', 1_234_567], ['1,234,567', 1_234_567], ['০', 0], ['5,000', 5000]]) {
    assert.equal(readWhole(typed), value, typed);
  }
  for (const typed of ['', '22,00', '2,2,00', ',200', '2200,', '2,,200', '2,2000', '1,234,56', '100,00,000', '2.2', '-5', '2 200', '2200tk', 'abc']) {
    assert.equal(readWhole(typed), null, JSON.stringify(typed));
  }
  assert.equal(readCount('2,2', 1, 50), null);
});

test('hundredths are exact in both directions', () => {
  for (const [typed, value] of [['12.5', 1250], ['১২.৫', 1250], ['12,5', 1250], ['12.34', 1234], ['12', 1200], ['0.29', 29], ['1.1', 110], ['8.2', 820]]) {
    assert.equal(readHundredths(typed), value, typed);
  }
  for (const typed of ['', '12abc', '12.5.6', '0.001', '12.345', '1,250', '12,5.0', '12.5,0', '-5', '.5', '5.', '1e1', ' ', '%5']) {
    assert.equal(readHundredths(typed), null, JSON.stringify(typed));
  }
  for (const [value, text] of [[1234, '12.34'], [1250, '12.5'], [1205, '12.05'], [1000, '10'], [5, '0.05'], [0, '0'], [-1250, '-12.5']]) {
    assert.equal(writeHundredths(value), text);
    if (value > 0) assert.equal(readHundredths(text), value);
  }
  assert.equal(asciiDigits('৳১২ টাকা'), '৳12 টাকা');
});
