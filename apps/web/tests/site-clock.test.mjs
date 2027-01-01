import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { before, test } from 'node:test';

import { parseSiteConfig } from '../lib/site-config.ts';
import { bookAt, factsNow, priceFacts, priceText } from '../lib/site-price.ts';
import { conservative } from '../lib/site-static.ts';
import { bundle, textOf } from './helpers/site-render.mjs';

/**
 * D1 to D3: one source for every price. The clock stands one minute before and one minute after
 * a change, and every number on `/`, `/bn`, `/fees` and `/bn/fees` is the one that counts then,
 * with the live answer and without it.
 */

const DAY = '2027-03-01T00:00:00+06:00';
const AT = Date.parse(DAY);
const MINUTE = 60_000;

const plan = (code, name, price, fee, more = {}) => ({
  code,
  name_en: name,
  name_bn: `${name}-bn`,
  price_monthly_paisa: price,
  price_yearly_paisa: price * 10,
  seller_fee_bps: fee,
  sms_segments: 50,
  auto_calls: 20,
  ai_parse_monthly: 1000,
  ai_helpers_monthly: 30,
  priority_support: false,
  trial_days: 0,
  on_sale: true,
  ...more,
});

/** Two books that share no price, so a number of the wrong one cannot hide. */
const OLD = {
  seller_fee_bps: 1100,
  creator_fee_bps: 0,
  payout_fee_bps: 0,
  benefits: { metered: true, sms_segments: 51, auto_calls: 21 },
  ad_bonus: { sms_per_1000: 52, calls_per_1000: 11, sms_cap: 1000, calls_cap: 100 },
  plans: [plan('free', 'Free', 0, 1100, { sms_segments: 51, auto_calls: 21 }), plan('starter', 'Growth', 61_100, 610, { sms_segments: 211, auto_calls: 53, trial_days: 6 }), plan('pro', 'Pro', 161_100, 410, { sms_segments: 611, auto_calls: 213, priority_support: true })],
  packs: [{ code: 'SMS_200', kind: 'SMS', name_en: '201 SMS', name_bn: '২০১ এসএমএস', units: 201, price_paisa: 9_100 }],
};
const NEW = {
  seller_fee_bps: 1700,
  creator_fee_bps: 0,
  payout_fee_bps: 250,
  benefits: { metered: true, sms_segments: 77, auto_calls: 27 },
  ad_bonus: { sms_per_1000: 78, calls_per_1000: 17, sms_cap: 1000, calls_cap: 100 },
  plans: [plan('free', 'Free', 0, 1700, { sms_segments: 77, auto_calls: 27 }), plan('starter', 'Growth', 77_700, 870, { sms_segments: 277, auto_calls: 87, trial_days: 8 }), plan('pro', 'Pro', 187_700, 370, { sms_segments: 877, auto_calls: 287, priority_support: true })],
  packs: [{ code: 'SMS_200', kind: 'SMS', name_en: '207 SMS', name_bn: '২০৭ এসএমএস', units: 207, price_paisa: 17_700 }],
};
const offer = (id, ends_at) => ({ id, name_en: `Offer ${id}`, name_bn: `অফার ${id}`, rule_en: `rule ${id}`, rule_bn: `নিয়ম ${id}`, ends_at });
const answer = (book, next = null, offers = []) => ({ pricing: { vat_bps: 1500, vat_included: true, effective_from: book === NEW ? DAY : '2026-01-01T00:00:00+06:00', ...book, next: next && { version: 9, effective_from: DAY, metered: true, ...next } }, offers, couriers: ['steadfast'] });

/** What the build read before the change: the old book, and the new one waiting. */
const BUILD = conservative(parseSiteConfig(answer(OLD, NEW)));
const ONLY = (book) => conservative(parseSiteConfig(answer(book)));

let draw;
before(async () => {
  const { page } = await bundle(`
    import { createElement as h } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { FeesBody } from '@/components/site/FeesPage';
    import { HomeBody } from '@/components/site/SiteHome';
    import { PriceContext } from '@/components/site/prices';
    export const page = (path, locale, config, book) =>
      renderToStaticMarkup(h(PriceContext.Provider, { value: { locale, book } }, h(path === '/fees' ? FeesBody : HomeBody, { locale, config })));
  `);
  draw = (path, locale, build, now, live = null) => textOf(page(path, locale, build, bookAt(factsNow(priceFacts(build), live), now)));
});

const PAGES = [['/', 'en'], ['/', 'bn'], ['/fees', 'en'], ['/fees', 'bn']];

test('a minute before the change every number is the old one, a minute after the new one', () => {
  for (const [path, locale] of PAGES) {
    const where = `${locale} ${path}`;
    const old = draw(path, locale, ONLY(OLD), AT);
    const now = draw(path, locale, ONLY(NEW), AT);
    assert.notDeepEqual(old, now, where);
    // Before: today's page, and on /fees one note more that tells what comes (its day, its fees).
    const before = draw(path, locale, BUILD, AT - MINUTE);
    const told = before.filter((line) => !old.includes(line));
    assert.equal(told.length, path === '/fees' ? 2 : 0, `${where}: ${told}`);
    assert.deepEqual(before.filter((line) => !told.includes(line)), old, where);
    // After: nothing of the old book is left, with no answer from the API at all.
    assert.deepEqual(draw(path, locale, BUILD, AT + MINUTE), now, where);
    assert.deepEqual(draw(path, locale, BUILD, AT), now, `${where}: the minute itself`);
  }
});

test('the live answer replaces every number at once', () => {
  const live = parseSiteConfig(answer(NEW));
  for (const [path, locale] of PAGES) {
    assert.deepEqual(draw(path, locale, ONLY(OLD), AT - MINUTE, live), draw(path, locale, ONLY(NEW), AT - MINUTE), `${locale} ${path}`);
  }
});

test('no page names two seller fees for one plan', () => {
  const digits = (text) => text.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)));
  for (const [book, gone] of [[OLD, NEW], [NEW, OLD]]) {
    const rates = (prices) => prices.plans.map((p) => `${p.seller_fee_bps / 100}%`);
    for (const [path, locale] of PAGES) {
      const text = digits(draw(path, locale, ONLY(book), AT).join('\n'));
      for (const rate of rates(gone)) assert.ok(!new RegExp(`(^|[^0-9.])${rate.replace('.', '\\.')}`, 'm').test(text), `${locale} ${path}: ${rate}`);
      assert.ok(text.includes(rates(book)[0]), `${locale} ${path} names the fee`);
    }
  }
});

test('a headline fee that disagrees with Free gives way to the plan', () => {
  const odd = parseSiteConfig(answer({ ...OLD, seller_fee_bps: 900 }));
  assert.equal(bookAt(priceFacts(odd), AT).pricing.seller_fee_bps, 1100);
});

test('no API, an API without prices, and an API without plans', () => {
  const build = priceFacts(ONLY(OLD));
  // No answer, or one without whole prices: the build's prices stay, all of them.
  assert.deepEqual(factsNow(build, null), build);
  const broken = parseSiteConfig({ pricing: { seller_fee_bps: 900 } });
  assert.equal(broken.pricing, null);
  assert.deepEqual(factsNow(build, broken).pricing, build.pricing);
  // An older API: its fee everywhere, no plan table and no plan of the build beside it.
  const bare = parseSiteConfig(answer({ ...OLD, seller_fee_bps: 1300, plans: [], packs: [] }));
  const text = draw('/fees', 'en', ONLY(OLD), AT, bare).join('\n');
  assert.ok(text.includes('13%') && !text.includes('11%') && !text.includes('6.1%'), text);
  // A version that waits, from an API that says only its fees: the rest stays as it is.
  const short = parseSiteConfig({ pricing: { ...answer(OLD).pricing, next: { effective_from: DAY, seller_fee_bps: 1700, plans: NEW.plans, metered: true } } });
  const book = bookAt(priceFacts(short), AT).pricing;
  assert.equal(book.seller_fee_bps, 1700);
  assert.deepEqual(book.packs, short.pricing.packs);
  assert.deepEqual(book.benefits, short.pricing.benefits);
});

test('an ended offer is gone, without an answer too', () => {
  const offers = [offer('a', DAY), offer('b', '2027-06-01T00:00:00+06:00')];
  const build = conservative(parseSiteConfig(answer(OLD, null, offers)));
  const names = (now) => bookAt(priceFacts(build), now).offers.map((o) => o.id);
  assert.deepEqual(names(AT - MINUTE), ['a', 'b']);
  assert.deepEqual(names(AT + MINUTE), ['b']);
  const text = draw('/fees', 'en', build, AT + MINUTE).join('\n');
  assert.ok(text.includes('Offer b') && !text.includes('Offer a'));
  // The live answer's offers count, also when it has none any more.
  assert.deepEqual(factsNow(priceFacts(build), parseSiteConfig(answer(OLD))).offers, []);
});

test('a sentence takes its prices from the book and its other form while withdrawals cost something', () => {
  const prices = bookAt(priceFacts(ONLY(NEW)), AT).pricing;
  assert.equal(priceText('{fee} on top, creators {creator}', undefined, prices, 'en'), '17% on top, creators 0%');
  assert.equal(priceText('Nothing.', 'We keep {payout}.', prices, 'bn'), 'We keep ২.৫%.');
  assert.equal(priceText('Nothing.', 'We keep {payout}.', { ...prices, payout_fee_bps: 0 }, 'bn'), 'Nothing.');
});

test('no component of the site reads a price past the one source', () => {
  const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
  for (const file of ['FeeTable', 'FeesPage', 'SiteHome', 'RolePages', 'FeeNumbers', 'FAQ', 'Door', 'FinalDoors']) {
    const source = read(`components/site/${file}.tsx`);
    assert.doesNotMatch(source, /_fee_bps[^,]*percent|percent\(|config\.pricing\.(seller|creator|payout)|pricing\[|feeSum\(config/, file);
  }
  // The live answer is asked for once and read by the price context alone.
  assert.match(read('components/site/prices.tsx'), /bookAt\(factsNow\(facts, live\), now\)/);
  assert.match(read('components/site/SiteChrome.tsx'), /<PriceProvider locale=\{locale\} facts=\{priceFacts\(config\)\}/);
});
