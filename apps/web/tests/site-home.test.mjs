import assert from 'node:assert/strict';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { before, test } from 'node:test';

import { homeWords } from '../lib/home-words.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { taka } from '../lib/fees.ts';
import { calcMonth, wholeTaka } from '../lib/site-home.ts';
import { bookAt, priceFacts } from '../lib/site-price.ts';
import { conservative } from '../lib/site-static.ts';
import { bundle, textOf } from './helpers/site-render.mjs';

/** D9 to D14: the homepage for both readers, drawn from the real components. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const plan = (code, fee, month) => ({ code, name_en: code, name_bn: code, price_monthly_paisa: month, price_yearly_paisa: month * 10, trial_days: 0, on_sale: code !== 'free', seller_fee_bps: fee, sms_segments: 50, auto_calls: 20, ai_parse_monthly: 1000, priority_support: false, sort: 0 });
const config = (fee, payout = 0) =>
  conservative(
    parseSiteConfig({
      pricing: { seller_fee_bps: fee, creator_fee_bps: 0, payout_fee_bps: payout, vat_bps: 1500, vat_included: true, next: null, packs: [], benefits: { metered: true, sms_segments: 50, auto_calls: 20 }, ad_bonus: { sms_per_1000: 50, calls_per_1000: 10, sms_cap: 1000, calls_cap: 100 }, plans: [plan('free', fee, 0), plan('starter', 700, 49_900), plan('pro', 500, 149_900)] },
      offers: [{ id: 'w', type: 'WELCOME_DEAL', name_en: 'Welcome', name_bn: 'স্বাগতম', rule_en: 'First deal free of the fee.', rule_bn: 'প্রথম ডিলে ফি নেই।', ends_at: '2099-03-19T00:00:00+06:00' }],
      couriers: ['steadfast', 'pathao', 'redx'],
    }),
  );

let draw;
let html;
let CALC;
before(async () => {
  const { page, CALC: ranges } = await bundle(`
    import { createElement as h } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { HomeBody } from '@/components/site/SiteHome';
    import { PriceContext } from '@/components/site/prices';
    export { CALC } from '@/components/site/HomeLive';
    export const page = (locale, config, book) =>
      renderToStaticMarkup(h(PriceContext.Provider, { value: { locale, book } }, h(HomeBody, { locale, config })));
  `);
  CALC = ranges;
  draw = (locale, build) => page(locale, build, bookAt(priceFacts(build), Date.now()));
  html = { en: draw('en', config(1500)), bn: draw('bn', config(1500)) };
});

const shape = (value) =>
  Array.isArray(value) ? value.map(shape) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).map((key) => [key, shape(value[key])])) : typeof value;

test('both languages say the same things', () => {
  assert.deepEqual(shape(homeWords.bn), shape(homeWords.en));
});

test('D9: one page, one h1, both readers in the HTML and readable without a script', () => {
  for (const locale of ['en', 'bn']) {
    const page = html[locale];
    const t = homeWords[locale];
    assert.equal((page.match(/<h1/g) ?? []).length, 1, locale);
    const text = textOf(page).join(' ').replace(/\u00a0/g, ' ');
    for (const words of [t.hero.seller.h1, t.hero.creator.h1, t.more.seller.title, t.more.creator.title, t.calc.seller.title, t.calc.creator.title, t.faq.paySeller.q, t.faq.payCreator.q, t.route.backStops[0].title]) {
      assert.ok(text.includes(words), `${locale}: ${words}`);
    }
    // The switch is a script's work; without one its words all show and the switch does not.
    assert.match(page, /<noscript><style>\[data-site-role\] \[data-for\],\[data-site-role\] \[data-when\]\{display:revert!important\}/, locale);
    // In this order, and nothing of the old page between.
    const order = ['id="hero-title"', 'id="route"', 'id="calculator"', t.more.seller.title, 'id="safe"', 'id="fees"', 'id="faq"', 'data-door="seller"', 'data-cta-pos="mobile_row"'];
    const at = order.map((part) => page.indexOf(part));
    assert.ok(at.every((place, i) => place > 0 && (i === 0 || place > at[i - 1])), `${locale}: ${at}`);
  }
});

test('the reader is picked before the first paint, and only by a known word', () => {
  const boot = /__html: ROLE_BOOT/.test(read('components/site/SiteHome.tsx')) && /<script>(try\{var e=document[^<]*)<\/script>/.exec(html.en)[1];
  const pick = (search, kept) => {
    let role = 'seller';
    new Function('document', 'location', 'localStorage', 'URLSearchParams', boot)({ currentScript: { parentElement: { setAttribute: (_n, v) => (role = v) } } }, { search }, { getItem: () => kept }, URLSearchParams);
    return role;
  };
  assert.equal(pick('', null), 'seller');
  assert.equal(pick('?role=creator', null), 'creator');
  assert.equal(pick('?role=seller', 'creator'), 'seller');
  assert.equal(pick('', 'creator'), 'creator');
  assert.equal(pick('?role=admin', null), 'seller');
});

test('D10: the parcel uses the fee of today, and says who pays whom only while it is so', () => {
  const at = (fee) => textOf(draw('en', config(fee))).join(' ');
  assert.ok(at(1500).includes('৳32.40') && at(1500).includes('৳1,551.60') && at(1500).includes('15% of that'));
  assert.ok(at(1000).includes('৳21.60') && at(1000).includes('৳1,562.40') && at(1000).includes('10% of that'));
  assert.ok(textOf(html.bn).join(' ').includes('৳৩২.৪০'));
  assert.match(read('components/site/HomeLive.tsx'), /useLiveConfig\(\)\?\.money\.escrow_live \? escrow : direct/);
  // Every sentence about who holds the money has its other form.
  for (const t of Object.values(homeWords)) {
    for (const words of [t.rules.escrow.line, t.faq.paySeller.escrow, t.faq.payCreator.escrow, t.more.seller.escrowPay, t.more.creator.escrowPay]) assert.ok(words.length > 20);
  }
});

test('no sentence promises creators a free ride while a withdrawal costs something', () => {
  const text = textOf(draw('en', config(1500, 250))).join(' ');
  assert.ok(text.includes('2.5%'));
  for (const gone of ['You keep your whole commission', 'We take nothing from it', 'Creators pay nothing']) assert.ok(!text.includes(gone), gone);
});

test('D11: the live counts show only when both are there, and nothing keeps their place', () => {
  assert.match(read('components/site/HomeLive.tsx'), /if \(counts\?\.live_deals == null \|\| counts\.creators == null\) return null;/);
  for (const page of Object.values(html)) assert.ok(!page.includes('data-testid="live-strip"'));
});

test('D13: the calculator counts whole paisa, and only the screen rounds', () => {
  // The audit's case: 5% of ৳270 is ৳13.50, not ৳14, so a month of 430 orders is ৳5,805.
  const audit = calcMonth(300, 5, 100);
  assert.equal(audit.commissionPaisa, 580_500);
  assert.equal(taka(wholeTaka(audit.commissionPaisa), 'en'), '৳5,805');
  assert.equal(audit.feePaisa, 0);
  assert.equal(audit.totalPaisa, audit.commissionPaisa);
  const most = calcMonth(6000, 25, 100, 1500);
  assert.deepEqual([most.salesPaisa, most.commissionPaisa, most.feePaisa, most.totalPaisa], [232_200_000, 58_050_000, 8_707_500, 66_757_500]);
});

test('every place of the three sliders pays what the settlement pays', () => {
  const { price, rate, week } = CALC;
  let seen = 0;
  for (const fee of [0, 500, 700, 1000, 1500]) {
    for (let p = price.min; p <= price.max; p += price.step) {
      for (let r = rate.min; r <= rate.max; r += rate.step) {
        // By hand, in whole paisa: the discount and the commission round down, the fee half up.
        const base = BigInt(p * 100) - (BigInt(p * 100) * 1000n) / 10_000n;
        const commission = (base * BigInt(r * 100)) / 10_000n;
        const charge = (commission * BigInt(fee) + 5000n) / 10_000n;
        for (let w = week.min; w <= week.max; w += week.step) {
          const month = calcMonth(p, r, w, fee);
          const tenths = (each) => Number(each * BigInt(w) * 43n);
          if (month.salesPaisa * 10 !== tenths(base) || month.commissionPaisa * 10 !== tenths(commission) || month.feePaisa * 10 !== tenths(charge) || month.totalPaisa * 10 !== tenths(commission + charge)) assert.fail(`${p} ${r} ${w} ${fee}`);
          seen += 1;
        }
      }
    }
  }
  assert.equal(seen, 241_500 * 5);
});

test('the sliders keep their ranges, and both readers see the same commission', () => {
  const start = calcMonth(CALC.price.start, CALC.rate.start, CALC.week.start, 1500);
  const words = textOf(html.en).join(' ');
  const say = (paisa) => taka(wholeTaka(paisa), 'en');
  for (const sum of [start.salesPaisa, start.commissionPaisa, start.feePaisa, start.totalPaisa]) assert.ok(words.includes(say(sum)), say(sum));
  assert.match(html.en, new RegExp(`data-testid="calc-earn">${say(start.commissionPaisa)}<`));
  assert.match(html.en, new RegExp(`data-testid="calc-sales">${say(start.salesPaisa)}<`));
  // Each slider has a name, limits and a value that is read aloud as it is written.
  for (const [locale, page] of Object.entries(html)) {
    const sliders = [...page.matchAll(/<label for="([^"]+)">[^<]+<\/label><output for="\1">([^<]+)<\/output><input id="\1" type="range" min="(\d+)" max="(\d+)" step="(\d+)" aria-valuetext="([^"]+)" value="(\d+)"\/>/g)];
    assert.equal(sliders.length, 3, locale);
    for (const [, , text, , , , spoken] of sliders) assert.equal(spoken, text);
  }
});

test('D14: every picture has its size and a second format, and only the first loads at once', () => {
  const images = [...html.en.matchAll(/<picture><source srcSet="([^"]+)" type="image\/avif"\/><img ([^>]*)\/><\/picture>/g)];
  assert.equal(images.length, (html.en.match(/<img /g) ?? []).length);
  assert.equal(images.filter(([, , img]) => !img.includes('loading="lazy"')).length, 1);
  assert.match(images[0][2], /fetchPriority="high"/);
  let weight = 0;
  for (const [, avif, img] of images) {
    assert.match(img, /width="\d+" height="\d+"/);
    const jpg = /src="([^"]+)"/.exec(img)[1];
    for (const file of [avif, jpg]) assert.ok(existsSync(new URL(`../public${file}`, import.meta.url)), file);
    weight += statSync(new URL(`../public${avif}`, import.meta.url)).size;
  }
  assert.ok(weight < 80_000, `${weight}`);
  // A made-up creator is called an example.
  assert.ok(html.en.includes('>Example</span>') && html.bn.includes('>উদাহরণ</span>'));
});
