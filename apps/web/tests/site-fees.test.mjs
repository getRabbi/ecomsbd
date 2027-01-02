import assert from 'node:assert/strict';
import { before, test } from 'node:test';

import { feeWords } from '../lib/fee-words.ts';
import { bestPlan, breakEven, choosable, planMonth } from '../lib/plans.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { bookAt, priceFacts, sliderEnd } from '../lib/site-price.ts';
import { conservative } from '../lib/site-static.ts';
import { bundle, textOf } from './helpers/site-render.mjs';

/** S4: the fees page. Which plan is cheapest comes from the price book and from nothing else. */

const plan = (code, fee, month, more = {}) => ({ code, name_en: code, name_bn: code, price_monthly_paisa: month, price_yearly_paisa: month * 10, trial_days: 0, on_sale: true, seller_fee_bps: fee, sms_segments: 50, auto_calls: 20, ai_parse_monthly: 1000, ai_helpers_monthly: 30, priority_support: false, ...more });
const NOW = [plan('free', 1500, 0), plan('starter', 700, 49_900, { trial_days: 7 }), plan('pro', 500, 149_900, { priority_support: true })];
const OTHER = [plan('free', 1000, 0), plan('starter', 600, 30_000), plan('pro', 300, 90_000)];
const pricing = (plans, more = {}) => ({
  seller_fee_bps: plans[0]?.seller_fee_bps ?? 1500,
  creator_fee_bps: 0,
  payout_fee_bps: 0,
  vat_bps: 1500,
  vat_included: true,
  benefits: { metered: true, sms_segments: 50, auto_calls: 20 },
  ad_bonus: { sms_per_1000: 50, calls_per_1000: 10, sms_cap: 1000, calls_cap: 100 },
  plans,
  packs: [{ code: 'SMS_200', kind: 'SMS', name_en: '200 SMS', name_bn: '২০০ SMS', units: 200, price_paisa: 9_900 }],
  next: null,
  ...more,
});
const config = (plans, more, offers = []) => conservative(parseSiteConfig({ pricing: pricing(plans, more), offers }));

let draw;
before(async () => {
  const { page } = await bundle(`
    import { createElement as h } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { FeesBody } from '@/components/site/FeesPage';
    import { PriceContext } from '@/components/site/prices';
    export const page = (locale, config, book) =>
      renderToStaticMarkup(h(PriceContext.Provider, { value: { locale, book } }, h(FeesBody, { locale, config })));
  `);
  draw = (locale, build) => page(locale, build, bookAt(priceFacts(build), Date.now()));
});

const cheapest = (plans, taka) => bestPlan(plans, taka * 100).code;
const shape = (value) => (value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).map((key) => [key, shape(value[key])])) : typeof value);

test('the cheapest plan changes exactly where the sums say, with the prices of today', () => {
  assert.equal(cheapest(NOW, 0), 'free');
  assert.equal(cheapest(NOW, 6_237), 'free');
  assert.equal(cheapest(NOW, 6_238), 'starter');
  // At ৳50,000 Growth and Pro cost the same: the cheaper plan, never an upsell.
  assert.equal(planMonth(NOW[1], 5_000_000), planMonth(NOW[2], 5_000_000));
  assert.equal(cheapest(NOW, 50_000), 'starter');
  assert.equal(cheapest(NOW, 50_001), 'pro');
});

test('another price book has other borders, and the slider reaches past the last one', () => {
  const borders = (plans) => choosable(plans).slice(1).map((one, i) => breakEven(choosable(plans)[i], one) / 100);
  assert.deepEqual(borders(NOW), [6_237.5, 50_000]);
  assert.deepEqual(borders(OTHER), [7_500, 20_000]);
  assert.equal(cheapest(OTHER, 7_500), 'free');
  assert.equal(cheapest(OTHER, 7_501), 'starter');
  assert.equal(cheapest(OTHER, 20_001), 'pro');
  for (const plans of [NOW, OTHER]) {
    const end = sliderEnd(plans) / 100;
    assert.equal(cheapest(plans, end), 'pro', `${end}`);
  }
  assert.equal(sliderEnd(NOW), 7_000_000);
  assert.equal(sliderEnd([]), 2_000_000);
});

test('the page marks one plan at the amount it starts with, and shows each total', () => {
  for (const [plans, best, totals] of [[NOW, 'starter', ['৳1,500', '৳1,199', '৳1,999']], [OTHER, 'starter', ['৳1,000', '৳900', '৳1,200']]]) {
    const html = draw('en', config(plans));
    assert.deepEqual([...html.matchAll(/data-plan="(\w+)" data-best=""/g)].map((m) => m[1]), [best]);
    assert.deepEqual([...html.matchAll(/data-testid="cost-\w+">([^<]+)</g)].map((m) => m[1]), totals);
    assert.equal((html.match(/<h1/g) ?? []).length, 1);
  }
  const html = draw('en', config(NOW));
  const text = textOf(html).join(' ');
  assert.ok(text.includes('7 days free, once per person') && text.includes('Support answers you first'));
  assert.ok(text.includes('৳248.40') && text.includes('৳3,450'), 'the two examples');
  // The slider says its value, and the cheapest plan is read aloud when it changes.
  assert.match(html, /<input id="fee-month" type="range" min="0" max="70000" step="500" aria-valuetext="৳10,000" value="10000"\/>/);
  assert.match(html, /aria-live="polite">Cheapest for you: starter, ৳1,199 in all\./);
  assert.ok(textOf(draw('bn', config(NOW))).join(' ').includes('৳১,১৯৯'));
});

test('what the design does not show is still there: the bonus, the packs and a change to come', () => {
  const next = { effective_from: '2099-02-01T00:00:00+06:00', seller_fee_bps: 1800, plans: [plan('free', 1800, 0), plan('starter', 900, 49_900), plan('pro', 600, 149_900)], metered: true };
  const text = textOf(draw('en', config(NOW, { next }))).join(' ');
  for (const words of ['Every ৳1,000 you spend', '50 SMS and 10 calls the next month', '200 SMS', '৳99', 'New prices from 1 February 2099', '18% on Free, 9% on Growth and 6% on Pro', 'at least 7 days before']) assert.ok(text.includes(words), words);
  assert.ok(!text.includes('is taken, VAT included'), 'the withdrawal fee does not change here');
  // Only the withdrawal fee changes: the notice says that, and not the fees that stay.
  const same = NOW.map((row) => ({ ...row }));
  const only = { effective_from: '2099-02-01T00:00:00+06:00', seller_fee_bps: 1500, payout_fee_bps: 250, plans: same, metered: true };
  const en = textOf(draw('en', config(NOW, { next: only }))).join(' ');
  for (const words of ['New prices from 1 February 2099', '2.5% is taken, VAT included']) assert.ok(en.includes(words), words);
  assert.ok(!en.includes('The fee is then'), 'no seller fee that stays');
  assert.ok(textOf(draw('bn', config(NOW, { next: only }))).join(' ').includes('২.৫% কাটা হবে, ভ্যাট সহ'));
  assert.ok(!textOf(draw('en', config(NOW))).join(' ').includes('New prices from'));
});

test('an API without plans, and one without prices, leave a page that makes sense', () => {
  const bare = textOf(draw('en', config([], { seller_fee_bps: 1300 }))).join(' ');
  assert.ok(bare.includes('13%') && !bare.includes('Free plan') && !bare.includes('Cheapest'));
  const none = draw('en', conservative(parseSiteConfig({})));
  assert.ok(none.includes('<h1') && !/৳|%/.test(textOf(none).join(' ')));
});

test('offers: one end date stands in the title, two stand with their offers', () => {
  const offer = (id, ends_at) => ({ id, name_en: `Offer ${id}`, name_bn: id, rule_en: `Rule ${id}.`, rule_bn: id, ends_at });
  const at = (...ends) => textOf(draw('en', config(NOW, {}, ends.map((end, i) => offer(`${i}`, end))))).join(' ');
  assert.ok(at('2099-03-19T00:00:00+06:00', '2099-03-19T09:00:00+06:00').includes('Offers until 19 March 2099'));
  const two = at('2099-03-19T00:00:00+06:00', '2099-04-19T00:00:00+06:00');
  assert.ok(two.includes('Offers now') && two.includes('Until 19 March 2099.') && two.includes('Until 19 April 2099.'));
});

test('both languages say the same things', () => {
  assert.deepEqual(shape(feeWords.bn), shape(feeWords.en));
});
