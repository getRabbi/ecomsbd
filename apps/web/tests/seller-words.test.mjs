import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { sellerWordsBn, sellerWordsEn } from '../lib/seller-words.ts';

/**
 * Seller final, D2: one word for each thing. No seller screen says "statement", "deal",
 * "listing" or "hire" as a thing; it says payment, product and job. The seller's screens are
 * the pages of `(seller)` and what they import; a word is a string key written in them.
 */
const web = fileURLToPath(new URL('../', import.meta.url));
const src = (file) => readFileSync(join(web, file), 'utf8');

/** What a creator reads inside a component that both sides use, or what the Studio alone shows. */
const CREATOR_SIDE = /^components\/(studio\/|admin\/|market-v2\/ShopProfile\.tsx$)/;

function resolve(from, spec) {
  const base = spec.startsWith('@/') ? join(web, spec.slice(2)) : spec.startsWith('.') ? join(web, dirname(from), spec) : null;
  if (!base) return null;
  for (const end of ['', '.ts', '.tsx', '/index.tsx', '/index.ts']) {
    const path = base + end;
    if (existsSync(path) && statSync(path).isFile()) return relative(web, path).replaceAll('\\', '/');
  }
  return null;
}

export function sellerFiles() {
  const seen = new Set();
  const queue = [];
  const walk = (dir) => {
    for (const name of readdirSync(join(web, dir))) {
      const path = `${dir}/${name}`;
      if (statSync(join(web, path)).isDirectory()) walk(path);
      else if (path.endsWith('.tsx')) queue.push(path);
    }
  };
  walk('app/(app)/(seller)');
  while (queue.length) {
    const file = queue.pop();
    if (seen.has(file) || CREATOR_SIDE.test(file) || !/\.tsx?$/.test(file)) continue;
    seen.add(file);
    if (file.startsWith('lib/')) continue; // words and rules, not screens
    for (const [, a, b] of src(file).matchAll(/from '([^']+)'|import\('([^']+)'\)/g)) {
      const next = resolve(file, a ?? b);
      if (next) queue.push(next);
    }
  }
  return [...seen].filter((file) => file.endsWith('.tsx')).sort();
}

/** Every word of the dictionary, from the string files (`'key': 'text'` or the text on the next line). */
export function dictionary() {
  const found = { en: new Map(), bn: new Map() };
  for (const name of readdirSync(join(web, 'lib')).filter((file) => file.endsWith('.ts') && file !== 'seller-words.ts')) {
    const text = src(`lib/${name}`);
    for (const match of text.matchAll(/^\s*'([a-zA-Z][\w.-]*\.[\w.-]+)':\s*\n?\s*(['"`])((?:\\.|(?!\2).)*)\2/gms)) {
      const side = /[ঀ-৿]/.test(match[3]) ? 'bn' : 'en';
      if (!found[side].has(match[1])) found[side].set(match[1], match[3]);
    }
  }
  return found;
}

const NOT = /\b(deals?|listings?|statements?|hires|a hire|the hire|hire (campaigns?|offers?))\b/i;
const NOT_BN = /ডিল|লিস্টিং|স্টেটমেন্ট|হায়ার/;

export function offenders() {
  const words = dictionary();
  // What a shop reads instead, where the Studio has the same sentence (`ShopWords`).
  for (const [key, text] of Object.entries(sellerWordsEn)) words.en.set(key, text);
  for (const [key, text] of Object.entries(sellerWordsBn)) words.bn.set(key, text);
  const bad = [];
  for (const file of sellerFiles()) {
    const text = src(file);
    const keys = new Set([...text.matchAll(/['"`]([a-zA-Z][\w-]*(?:\.[\w-]+)+)['"`]/g)].map((m) => m[1]));
    // `t(`x.${kind}`)` and `t(`x.${kind}.hint`)`: every key of that form.
    for (const [, start, rest] of text.matchAll(/`([a-zA-Z][\w-]*(?:\.[\w-]+)*\.)\$\{([^`]*)`/g)) {
      const tail = /\}((?:\.[\w-]+)*)$/.exec(rest)?.[1] ?? '';
      for (const key of words.en.keys()) if (key.startsWith(start) && key.endsWith(tail)) keys.add(key);
    }
    for (const key of keys) {
      const en = words.en.get(key);
      const bn = words.bn.get(key);
      if ((en && NOT.test(en)) || (bn && NOT_BN.test(bn))) bad.push(`${file}: ${key}: ${en ?? ''} | ${bn ?? ''}`);
    }
  }
  return bad;
}

/** Sentences that only the phone app has. */
const PHONE_ONLY = [
  'deal.inbox.protection',
  'deal.seller.contractsEmpty',
  'fee.bonus',
  'fee.bonusTitle',
  'fee.creatorsFreePayout',
  'fee.later',
  'fee.onlyPayout',
  'fee.saved',
  'fee.source.AD_BONUS',
  'fee.upTo',
  'lp.copyLink',
  'money.payToMissing',
  'mv.h.knowBody',
  'mv.h.listings',
  'mv.h.noListings',
  'mv.p.freeStartBody',
  'mv.p.hire',
  'mv.p.hireMost',
  'mv.p.noRates',
  'mv.x.inviteIs',
  'net.requestBody',
  'plan.breakEven',
  'plan.calcExample',
  'plan.fee',
  'plan.saveLine',
  'priv.shopHires',
  'trust.seller.subtitle',
];

/** In these files too, but only a creator reads it, or it is the courier's statement. */
const NOT_A_SHOP = [
  'acct.export.CREATOR_DEALS',
  'acct.export.CREATOR_HIRES',
  'auth.roleCreatorHint',
  'deal.offAir.CREATOR',
  'ea.c.meanwhile',
  'hire.g.joinHint',
  'hire.g.joined',
  'hire.w.myHires',
  'hire.w.protectedOnly',
  'money.creator.statementsEmpty',
  'nav.creatorDeals',
  'onb.creatorSubtitle',
  'onb.manualBody',
  'pal.placeholder.studio',
  'pal.studioDeals',
  'top.search.studio',
  'trust.level.unlocks.1',
  'trust.level.unlocks.3',
];

test('D2: a product is a product, a job a job, a payment a payment, on every seller screen', () => {
  const files = new Set(sellerFiles());
  for (const file of ['components/seller/work/SellerWork.tsx', 'components/listings/ListingSeller.tsx', 'components/seller/money/SellerMoney.tsx']) assert.ok(files.has(file), file);
  assert.deepEqual(offenders().filter((line) => !NOT_A_SHOP.includes(line.split(': ')[1])), []);
  // The menu, on every screen.
  const words = dictionary();
  for (const [, key] of src('lib/network-strings.ts').matchAll(/'(nav\.[\w.]+)':/g)) {
    assert.doesNotMatch(words.en.get(key) ?? '', NOT, key);
    assert.doesNotMatch(words.bn.get(key) ?? '', NOT_BN, key);
  }
});

test("a shop's own words stand in for sentences that exist, with the same places to fill", () => {
  const words = dictionary();
  const holes = (text) => [...text.matchAll(/\{(\w+)[|}]/g)].map((match) => match[1]).sort().join();
  for (const [side, own] of [['en', sellerWordsEn], ['bn', sellerWordsBn]]) {
    for (const [key, text] of Object.entries(own)) {
      if (PHONE_ONLY.includes(key)) continue;
      assert.ok(words[side].has(key), `${side} ${key}`);
      for (const hole of holes(text).split(',')) assert.ok(holes(words[side].get(key)).includes(hole), `${side} ${key}: {${hole}}`);
    }
  }
  // Every English change that needs one has its Bangla.
  for (const key of Object.keys(sellerWordsEn)) assert.ok(key in sellerWordsBn || !NOT_BN.test(words.bn.get(key) ?? ''), key);
  // The Studio keeps its own: only the shell of a shop turns them on.
  assert.match(src('components/shell.tsx'), /<ShopWords on=\{persona === 'seller'\}>/);
  assert.equal([...src('lib/shop-words.tsx').matchAll(/translate\([^)]*true\)/g)].length, 1);
});
