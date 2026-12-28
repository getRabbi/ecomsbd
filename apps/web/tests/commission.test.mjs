import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { estimateCommission } from '../lib/commission.ts';
import { cardEarnPaisa, earnFromTerms, earnPerOrderPaisa, emptyDraft } from '../lib/listings.ts';

/** QA-02: the browser's estimate against the cases the settlement engine passes. */
const { cases } = JSON.parse(
  readFileSync(new URL('../../../backend/tests/fixtures/commission_estimates.json', import.meta.url), 'utf8'),
);

for (const c of cases) {
  test(`QA-02: ${c.name}`, () => {
    const out = estimateCommission(c.terms, c.price_paisa, {
      units: c.units,
      deliveredBefore: c.delivered_before,
      newCustomer: c.new_customer,
      feeBps: c.fee_bps,
      priceIsDiscounted: c.price_is_discounted,
    });
    assert.equal(out.basePaisa, c.expect.base);
    assert.equal(out.commissionPaisa, c.expect.commission);
    assert.equal(out.bonusPaisa, c.expect.bonus ?? 0);
    assert.equal(out.feePaisa, c.expect.fee ?? 0);
    assert.equal(out.sellerCostPaisa, c.expect.seller_cost ?? c.expect.commission + (c.expect.bonus ?? 0));
  });
}

test('QA-02: every card, list and preview gives the same five amounts for ৳1,000', () => {
  const rows = [
    [{ basis: 'PERCENT', rate_bps: 1000 }, { ratePct: 10 }, 10_000],
    [{ basis: 'PERCENT', rate_bps: 1000, customer_discount_bps: 1000 }, { ratePct: 10, discountPct: 10 }, 9_000],
    [{ basis: 'PERCENT', rate_bps: 1000, cap_paisa_per_order: 7000 }, { ratePct: 10, capTaka: 70 }, 7_000],
    [{ basis: 'PERCENT', rate_bps: 1250 }, { ratePct: 12.5 }, 12_500],
    [{ basis: 'FIXED', fixed_paisa_per_unit: 6500 }, { basis: 'FIXED', fixedTaka: 65 }, 6_500],
  ];
  for (const [terms, draft, paisa] of rows) {
    assert.equal(earnFromTerms(terms, 100_000), paisa); // Seller Home, Deals, Creator Studio
    assert.equal(earnPerOrderPaisa({ ...emptyDraft(), ...draft }, 100_000), paisa); // the wizard's preview
    assert.equal(cardEarnPaisa({ category: 'x', display_price_paisa: 100_000, per_delivered_paisa: 1, commission: terms }), paisa);
  }
});
