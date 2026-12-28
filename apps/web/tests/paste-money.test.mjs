import assert from 'node:assert/strict';
import test from 'node:test';

import { codSetByHand, effectiveCod, orderTotalPaisa } from '../lib/cod.ts';
import { parseNoteKey, pasteMoney, pastePrefill } from '../lib/orders.ts';
import { opsBn, opsEn } from '../lib/ops-strings.ts';

/** QA-13: the paste box and the order form say the same money the API worked out. */

// `POST /orders/parse` for the reported message; backend/tests/test_paste_money.py asserts these values.
const answer = {
  customer_name: 'QA Demo', phones: [], selected_phone: null, address: 'Mirpur 10, Dhaka',
  items: [{ name: 'Jamdani Saree', quantity: 2, size: null, color: null, unit_price_paisa: 250_000, match: { status: 'NOT_FOUND' } }],
  cod_amount_paisa: null, delivery_fee_paisa: 10_000, delivery_included: false, items_total_paisa: 500_000, calculated_paisa: 510_000,
  notes: null, confidence: { name: 1, phone: 0, address: 0.5, items: 0.5, amount: 0 }, parser: 'deterministic',
  warnings: ['No Bangladeshi mobile number found'], needs_phone_selection: false, is_low_confidence: true, source_text: 'x',
  pricing: { cod_amount_paisa: 510_000, cod_source: 'CATALOG', delivery_fee_paisa: 10_000, warnings: [] },
};
const written = (cod, source = 'PARSED') => ({ ...answer, cod_amount_paisa: cod, pricing: { ...answer.pricing, cod_amount_paisa: cod, cod_source: source } });

/** The total the order form shows for a prefill, and what the courier collects. */
function composed(prefill) {
  const total = orderTotalPaisa(prefill.items.map((i) => ({ unitPricePaisa: i.unit_price_paisa, quantity: i.quantity })), prefill.delivery_fee_paisa ?? 0, 0);
  return { total, collect: effectiveCod(codSetByHand(prefill.cod_amount_paisa, total), prefill.cod_amount_paisa, total) };
}

test('the reported message: one product, one delivery charge, a calculated total', () => {
  assert.deepEqual(pasteMoney(answer), { itemsTotal: 500_000, delivery: 10_000, deliveryIncluded: false, cod: 510_000, written: false, differs: null });
  const prefill = pastePrefill(answer, 'x');
  assert.deepEqual(prefill.items, [{ name: 'Jamdani Saree', quantity: 2, unit_price_paisa: 250_000, variant_label: null }]);
  assert.equal(prefill.delivery_fee_paisa, 10_000);
  assert.deepEqual(composed(prefill), { total: 510_000, collect: 510_000 }, 'delivery counted once');
});

test('a written COD is kept, and the different sum is shown beside it', () => {
  assert.deepEqual([pasteMoney(written(510_000)).written, pasteMoney(written(510_000)).differs], [true, null]);
  for (const [cod, source] of [[500_000, 'PARSED'], [400_000, 'CHAT_MISMATCH']]) {
    const money = pasteMoney(written(cod, source));
    assert.deepEqual([money.cod, money.written, money.differs], [cod, true, 510_000]);
    assert.deepEqual(composed(pastePrefill(written(cod, source), 'x')), { total: 510_000, collect: cod });
  }
});

test('delivery inside the price, and an API without these fields', () => {
  const inside = { ...answer, delivery_fee_paisa: null, delivery_included: true, calculated_paisa: 500_000, pricing: { ...answer.pricing, cod_amount_paisa: 500_000, delivery_fee_paisa: 0 } };
  assert.deepEqual([pasteMoney(inside).deliveryIncluded, pasteMoney(inside).delivery, pasteMoney(inside).cod], [true, 0, 500_000]);
  const { pricing: _p, delivery_fee_paisa: _d, delivery_included: _i, items_total_paisa: _t, calculated_paisa: _c, ...older } = written(120_000);
  assert.deepEqual(pasteMoney(older), { itemsTotal: null, delivery: null, deliveryIncluded: false, cod: 120_000, written: true, differs: null });
});

test('every warning the parser writes reads in English and Bangla', async () => {
  const { readFileSync } = await import('node:fs');
  const source = ['deterministic.py'].map((f) => readFileSync(new URL(`../../../backend/app/orders/parser/${f}`, import.meta.url), 'utf8')).join('\n');
  // The sentences themselves, wherever the parser keeps them.
  const said = [...source.matchAll(/(?:warnings\.append\(\s*|^[A-Z_]+ = )"([^"\n]+)"/gm)].map((m) => m[1]).filter((s) => /^[A-Z]/.test(s) && s !== 'Nothing to parse');
  assert.ok(said.length >= 9, said.join('|'));
  for (const warning of [...said, '2 phone numbers found — choose the delivery number']) {
    const key = parseNoteKey(warning);
    assert.ok(key, warning);
    assert.ok(opsEn[key] && opsBn[key] && opsEn[key] !== opsBn[key], key);
  }
  assert.equal(parseNoteKey('AI_PARSE_UNAVAILABLE'), null);
});
