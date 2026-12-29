import assert from 'node:assert/strict';
import { test } from 'node:test';

import { dealsBn, dealsEn, lastLine, offerExtras, percentOffer, percentProblem, rateLabel } from '../lib/market-deals.ts';
import { percent } from '../lib/network.ts';

/** QA-06: what is typed is what is offered, and what both sides read. */

const say = (table) => (key, values = {}) => table[key].replace(/\{(\w+)\}/g, (_, name) => String(values[name]));

test('QA-06: the whole text is the percent, to two decimals', () => {
  for (const [text, bps] of [['12.5', 1250], ['১২.৫', 1250], ['12,5', 1250], [' 12.50 ', 1250], ['12.34', 1234], ['১২.৩৪', 1234], ['5', 500], ['50', 5000]]) {
    assert.deepEqual(percentOffer(text), { basis: 'PERCENT', rate_bps: bps }, text);
    assert.equal(percentProblem(text, say(dealsEn), 'en'), null, text);
  }
});

test('QA-06: anything else is refused and explained in both languages', () => {
  for (const text of ['12abc', '12.5.6', '0.001', '0', '-5', '1,2.5', '1.2,5', '12.', '.5', '12%', '1e1', '4.99', '50.01', '150', '1,250', '১২টা']) {
    assert.equal(percentOffer(text), null, text);
    assert.match(percentProblem(text, say(dealsEn), 'en'), /from 5 to 50, with at most two decimals/, text);
    assert.match(percentProblem(text, say(dealsBn), 'bn'), /৫ থেকে ৫০/, text);
  }
  for (const text of ['', '  ']) {
    assert.equal(percentOffer(text), null);
    assert.equal(percentProblem(text, say(dealsEn), 'en'), null, 'an empty box is not an error');
  }
  // The API's own limits win.
  const bounds = { min_bps: 750, max_bps: 2000 };
  assert.equal(percentOffer('7.49', bounds), null);
  assert.deepEqual(percentOffer('7.5', bounds), { basis: 'PERCENT', rate_bps: 750 });
  assert.match(percentProblem('30', say(dealsEn), 'en', bounds), /from 7\.5 to 20,/);
});

test('QA-06: 1234 basis points read 12.34% everywhere, in the reader\'s digits', () => {
  const terms = { basis: 'PERCENT', rate_bps: 1234 };
  assert.equal(rateLabel(terms), '12.34%');
  assert.equal(rateLabel(terms, 'bn'), '১২.৩৪%');
  assert.equal(rateLabel({ basis: 'FIXED', fixed_paisa_per_unit: 6550 }), '৳65.50');
  assert.equal(percent(1234, 'en'), '12.34%');
  assert.equal(percent(1234, 'bn'), '১২.৩৪%');
  assert.equal(percent(1005, 'en'), '10.05%');
  assert.equal(lastLine({ kind: 'OFFER', body: 'OFFER PERCENT 1234' }, say(dealsEn)), 'Offer: 12.34% per delivered order');
  assert.match(lastLine({ kind: 'OFFER', body: 'OFFER PERCENT 1234' }, say(dealsBn), 'bn'), /১২\.৩৪%/);
});

test('an offer shows the deal terms that stay, in both languages', () => {
  const terms = {
    basis: 'PERCENT',
    rate_bps: 1600,
    tiers: [{ min_delivered_in_month: 20, rate_bps: 1775 }],
    customer_discount_bps: 550,
    cap_paisa_per_order: 20_050,
    new_customer_bonus_paisa: 2_500,
  };
  assert.deepEqual(offerExtras(terms, say(dealsEn)), [
    '17.75% after 20 delivered in a month',
    'buyers get 5.5% off with the code',
    'at most ৳200.50 an order',
    '৳25 more for a new customer',
  ]);
  assert.deepEqual(offerExtras(terms, say(dealsBn), 'bn'), [
    'মাসে ২০টি ডেলিভারির পর ১৭.৭৫%',
    'কোডে ক্রেতার ছাড় ৫.৫%',
    'অর্ডারপ্রতি সর্বোচ্চ ৳২০০.৫০',
    'নতুন ক্রেতা হলে আরও ৳২৫',
  ]);
  // Nothing extra is claimed for a plain deal, an offer from before this rule, or no terms.
  assert.deepEqual(offerExtras({ basis: 'PERCENT', rate_bps: 1300, tiers: [], customer_discount_bps: 0, cap_paisa_per_order: null, new_customer_bonus_paisa: 0 }, say(dealsEn)), []);
  assert.deepEqual(offerExtras({ basis: 'FIXED', fixed_paisa_per_unit: 5000, tiers: terms.tiers }, say(dealsEn)), []);
  assert.deepEqual(offerExtras(null, say(dealsEn)), []);
});
