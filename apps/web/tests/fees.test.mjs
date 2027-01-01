import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { creditCopy, creditLimit } from '../lib/credit-limit.ts';
import { sellerBn } from '../lib/seller-strings.ts';
import {
  bannerOffer,
  codeStep,
  feeLines,
  feeOf,
  feeSum,
  feesCopy,
  fillFee,
  pct,
  taka,
  viewOfDeal,
  viewOfQuote,
} from '../lib/fees.ts';

const WEB = fileURLToPath(new URL('..', import.meta.url));
const read = (path) => readFileSync(join(WEB, path), 'utf8');

test('a ৳2,000 deal: the welcome offer takes the whole ৳200 fee', () => {
  const plain = feeSum(200_000, 1000);
  assert.deepEqual([plain.feePaisa, plain.totalPaisa], [20_000, 220_000]);
  const welcome = feeSum(200_000, 1000, { toBps: 0, capPaisa: 50_000 });
  assert.deepEqual([welcome.grossPaisa, welcome.discountPaisa, welcome.feePaisa, welcome.totalPaisa], [20_000, 20_000, 0, 200_000]);
});

test('a ৳10,000 deal: the offer stops at its ৳500 limit', () => {
  const capped = feeSum(1_000_000, 1000, { toBps: 0, capPaisa: 50_000 });
  assert.deepEqual([capped.grossPaisa, capped.discountPaisa, capped.totalPaisa], [100_000, 50_000, 1_050_000]);
});

test('the fee rounds half up, as the API does', () => {
  assert.equal(feeOf(5, 1000), 1);
  assert.equal(feeOf(4, 1000), 0);
  assert.equal(feeOf(12_345, 1000), 1235);
});

test('the breakdown: what the creator gets, the fee, the offer by name, what you pay', () => {
  const quote = {
    creator_paisa: 200_000,
    fee_gross_paisa: 20_000,
    discount_paisa: 20_000,
    fee_paisa: 0,
    seller_total_paisa: 200_000,
    seller_fee_bps: 1000,
    promotion: { name_en: 'First deal free of fees', name_bn: 'প্রথম ডিলে ফি নেই' },
    locked: null,
  };
  assert.deepEqual(
    feeLines(viewOfQuote(quote), 'en').map((line) => `${line.label}: ${line.value}`),
    ['Creator gets: ৳2,000', 'ecomsbd fee 10% (VAT included): ৳200', 'First deal free of fees: −৳200', 'You pay: ৳2,000'],
  );
  const bn = feeLines(viewOfQuote(quote), 'bn');
  assert.equal(bn[1].value, '৳২০০');
  assert.equal(bn[2].label, 'প্রথম ডিলে ফি নেই');
  // A made deal stores its fee with the discount already off.
  const made = viewOfDeal(200_000, 5_000, 15_000);
  assert.deepEqual([made.grossPaisa, made.totalPaisa], [20_000, 205_000]);
  assert.deepEqual(feeLines(viewOfDeal(100, 10), 'en').map((line) => line.key), ['creator', 'fee', 'total']);
});

test('money reads the same in both languages, paisa only when there are some', () => {
  assert.equal(taka(123_450, 'en'), '৳1,234.50');
  assert.equal(taka(200_000, 'bn'), '৳২,০০০');
  assert.equal(taka(-20_000, 'en'), '−৳200');
});

test('the code field: ask, refused, offer to use, done', () => {
  assert.equal(codeStep(null, false), 'ask');
  assert.equal(codeStep({ valid: false }, false), 'bad');
  assert.equal(codeStep({ valid: true }, false), 'offer');
  assert.equal(codeStep({ valid: true }, true), 'done');
  const field = read('components/fees/CodeField.tsx');
  assert.match(field, /if \(!can\('billing\.manage'\)\) return null;/);
  assert.match(field, /answer\.message_bn : answer\.message_en/, "the API's own sentence");
});

test('the banner shows the first offer that still saves something on a deal', () => {
  const item = { use_at: 'DEAL', uses_left: 1, left_paisa: 100, id: 'a' };
  const mine = (items) => ({ items, used: [], held: [], saved_paisa: 0, phone: {} });
  assert.equal(bannerOffer(null), null);
  assert.equal(bannerOffer(mine([])), null);
  assert.equal(bannerOffer(mine([{ ...item, use_at: 'PACK' }, { ...item, uses_left: 0 }, { ...item, left_paisa: 0 }])), null);
  assert.equal(bannerOffer(mine([{ ...item, use_at: 'PACK' }, { ...item, id: 'b', left_paisa: null }])).id, 'b');
});

test('an SMS or call limit opens Top up on the plan page', () => {
  assert.equal(creditLimit({ entitlement: 'sms_segments_monthly' }), true);
  assert.equal(creditLimit({ entitlement: 'voice_calls_monthly' }), true);
  assert.equal(creditLimit({ entitlement: 'courier_accounts' }), false);
  assert.equal(creditLimit(null), false);
  assert.ok(creditCopy.en && creditCopy.bn);
  // Plans (Q3): every limit error carries `top_up: true`; its button goes to the packs.
  assert.equal(creditLimit({ top_up: true }), true);
  assert.match(read('components/ui.tsx'), /creditLimit\(error\.details\) \? \(\s*<Link href=\{CREDIT_HREF\}/);
  assert.match(read('lib/credit-limit.ts'), /CREDIT_HREF = '\/creators\/plan#top-up'/);
});

test('Bangla and English say the same things with the same placeholders', () => {
  const walk = (en, bn, path) => {
    if (typeof en === 'string') {
      assert.ok(bn.trim(), path);
      const names = (text) => [...text.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort();
      assert.deepEqual(names(bn), names(en), path);
      return;
    }
    assert.deepEqual(Object.keys(bn), Object.keys(en), path);
    for (const key of Object.keys(en)) walk(en[key], bn[key], `${path}.${key}`);
  };
  walk(feesCopy.en, feesCopy.bn, 'feesCopy');
  assert.equal(fillFee('{a} of {b}', { a: '1', b: '2' }), '1 of 2');
});

test('with a withdrawal fee the words name the rate, and without one they stay as they were', () => {
  assert.equal(feesCopy.en.creatorsFree, 'Creators pay nothing.');
  assert.equal(feesCopy.bn.creatorsFree, 'ক্রিয়েটরদের কোনো ফি নেই।');
  for (const [locale, rate] of [['en', '2.5%'], ['bn', '২.৫%']]) {
    const c = feesCopy[locale];
    for (const text of [c.creatorsFreePayout, c.feeLinePayout, c.creatorPagePayout]) {
      // The number is never typed: only the live rate fills it in.
      assert.doesNotMatch(text, /[0-9০-৯]/);
      assert.ok(fillFee(text, { payout: pct(250, locale), rate: pct(1000, locale) }).includes(rate), text);
      assert.doesNotMatch(text, /pay nothing/);
    }
  }
  const breakdown = read('components/fees/FeeBreakdown.tsx');
  assert.match(breakdown, /payout \? fillFee\(c\.creatorsFreePayout/);
});

test('every place that shows a deal price uses the one breakdown', () => {
  for (const [file, pattern] of [
    ['components/market/SponsoredCard.tsx', /<DealFee type="SPONSOR"[\s\S]*<MadeDealFee/],
    ['components/seller/work/JobPage.tsx', /<MadeDealFee/],
    ['components/listings/OrderMoney.tsx', /<DealOffers locked=/],
    ['components/seller/creators/HireOffer.tsx', /<DealOffers locked=/],
    ['app/(app)/(seller)/creators/campaigns/[id]/page.tsx', /<HireFee/],
    ['components/seller/home/NewShop.tsx', /\/fees\/quote\?amount=/],
    ['components/seller/money/Bills.tsx', /<OfferBanner/],
  ]) {
    assert.match(read(file), pattern, file);
  }
  assert.equal(feesCopy.en.verifyPhone, 'Verify phone');
  assert.match(read('components/fees/OfferBanner.tsx'), /\{c\.verifyPhone\}/);
});

test('the old plan addresses open the workstation page', () => {
  for (const name of ['plans', 'pricing', 'subscription', 'upgrade']) {
    assert.match(read(`app/(app)/(shared)/${name}/page.tsx`), /redirect\('\/workstation'\)/, name);
  }
});

/** Text a person can read: quoted strings and JSX text, without comments and code keys. */
function userText(source) {
  const bare = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/[^\n]*/g, '$1');
  const quoted = [...bare.matchAll(/'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)].map((m) => m[1] ?? m[2] ?? m[3] ?? '');
  const jsx = [...bare.matchAll(/>([^<>{}]+)</g)].map((m) => m[1]);
  return [...quoted, ...jsx];
}

// Plans program (2026-12-22): plans are back, optional. Plan words live only where plans are
// explained or sold; nowhere else is a shop asked to upgrade.
const PLAN_FILES = new Set(['lib/plans.ts', 'components/fees/PlansCard.tsx', 'components/fees/PlanCalc.tsx', 'components/site/FeesPage.tsx', 'components/seller/money/Bills.tsx']);

test('plan words only where plans are explained: no Starter, Pro or upgrade elsewhere', () => {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(WEB, dir), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (/\.tsx?$/.test(entry.name)) files.push(path);
    }
  };
  for (const dir of ['app', 'components', 'lib']) walk(dir);
  const found = [];
  for (const file of files) {
    // The legal pages are the operator's, the admin panel is not for shops, and "Pro" is also a trust level.
    if (/^app\/(admin|terms|privacy-policy)\//.test(file) || file.startsWith('components/admin/') || file === 'lib/market-trust.ts') continue;
    if (PLAN_FILES.has(file)) continue;
    for (const text of userText(read(file))) {
      // The /fees page's plans block in the site copy names the plans by their fees.
      if (file === 'lib/site-copy.ts' && text.includes('{pro}')) continue;
      // The plan page says which plan a shop has.
      if (file === 'lib/seller-strings.ts' && text === sellerBn['s.plan.on']) continue;
      if (/\bStarter\b|\bPro plan\b|\bPro\b(?= |$)|\b[Uu]pgrade (?:your|to|now|the plan)\b|paid plan|your plan\b|প্ল্যানে আছে|প্ল্যান নিন|প্ল্যান কিন/.test(text)) {
        found.push(`${file}: ${text.trim().slice(0, 80)}`);
      }
    }
  }
  assert.deepEqual(found, []);
});

// Plans program Q4 (2026-12-22): Free's fee is 15 % from its date. No site copy, page or JSON-LD
// may still say "10 %" for it; every fee shown comes from site-config. A buyer discount ("10%
// off", "১০% ছাড়") is not the fee, nor is the Terms' "10% until the date we announce".
test('no copy says 10 % where it means the Free fee', () => {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(WEB, dir), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (/\.tsx?$/.test(entry.name)) files.push(path);
    }
  };
  for (const dir of ['app', 'components', 'lib']) walk(dir);
  const found = [];
  for (const file of files) {
    if (/^app\/admin\//.test(file) || file.startsWith('components/admin/')) continue;
    for (const text of userText(read(file))) {
      for (const match of text.matchAll(/(?:\b10|১০)\s?(?:%|percent|শতাংশ)/g)) {
        const near = text.slice(Math.max(0, match.index - 40), match.index + 40);
        if (/\boff\b|ছাড়|discount|until|পর্যন্ত/.test(near)) continue;
        found.push(`${file}: ${near.trim()}`);
      }
    }
  }
  assert.deepEqual(found, []);
  // The terms name no rate at all: they send the reader to the Fees page (audit, phase 2).
  const terms = read('app/terms/content.ts');
  assert.match(terms, /The Fees page shows the rate of each plan/);
  assert.doesNotMatch(terms, /\d+% on Free|ফ্রি প্ল্যানে [০-৯]+%/);
});

test('a pack this shop cannot use is explained in both languages, once per kind', async () => {
  const { feesCopy, notUsableKeys } = await import('../lib/fees.ts');
  const calls = { code: 'CALLS_100', kind: 'CALLS' };
  assert.deepEqual(notUsableKeys({ packs: [], not_usable: [calls, { ...calls, code: 'CALLS_500' }, { code: 'SMS_200', kind: 'SMS' }] }), ['noCalls', 'noSms']);
  // An API from before this field: every pack is as it was.
  assert.deepEqual(notUsableKeys({ packs: [calls] }), []);
  for (const key of ['noCalls', 'noSms', 'callsOff']) assert.ok(feesCopy.en[key] && feesCopy.bn[key] && feesCopy.en[key] !== feesCopy.bn[key], key);
});
