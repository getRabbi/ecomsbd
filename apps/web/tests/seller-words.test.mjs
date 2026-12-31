import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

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
  for (const name of readdirSync(join(web, 'lib')).filter((file) => file.endsWith('.ts'))) {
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
  const bad = [];
  for (const file of sellerFiles()) {
    const text = src(file);
    const keys = new Set([...text.matchAll(/['"`]([a-zA-Z][\w-]*(?:\.[\w-]+)+)['"`]/g)].map((m) => m[1]));
    // `t(`x.${kind}`)`: every key that starts so.
    for (const [, start] of text.matchAll(/`([a-zA-Z][\w-]*(?:\.[\w-]+)*\.)\$\{/g)) for (const key of words.en.keys()) if (key.startsWith(start)) keys.add(key);
    for (const key of keys) {
      const en = words.en.get(key);
      const bn = words.bn.get(key);
      if ((en && NOT.test(en)) || (bn && NOT_BN.test(bn))) bad.push(`${file}: ${key}: ${en ?? ''} | ${bn ?? ''}`);
    }
  }
  return bad;
}

/** Screens in their final form, phase by phase; at the end this list is every seller file. */
export const FINISHED = [
  'app/(app)/(seller)/creators/layout.tsx',
  'app/(app)/(seller)/creators/orders/page.tsx',
  'app/(app)/(seller)/creators/shop-profile/page.tsx',
  'app/(app)/(seller)/creators/work/page.tsx',
  'app/(app)/(seller)/home/page.tsx',
  'components/icons.tsx',
  'components/market-v2/SellerHome.tsx',
  'components/market-v2/actions.tsx',
  'components/seller/ShopSetupLine.tsx',
  'components/seller/home/NewShop.tsx',
  'components/seller/home/SellerHome.tsx',
  'components/seller/parts.tsx',
  'components/seller/shop/EditPart.tsx',
  'components/seller/shop/Reviews.tsx',
  'components/seller/shop/ShopPage.tsx',
  'components/seller/work/SellerWork.tsx',
];

test('D2: a product is a product, a job a job, a payment a payment, on every finished seller screen', () => {
  const files = new Set(sellerFiles());
  for (const file of FINISHED) assert.ok(existsSync(join(web, file)), file);
  assert.ok(files.has('components/seller/work/SellerWork.tsx'));
  assert.deepEqual(offenders().filter((line) => FINISHED.includes(line.split(': ')[0])), []);
  // The menu, on every screen.
  const words = dictionary();
  for (const [, key] of src('lib/network-strings.ts').matchAll(/'(nav\.[\w.]+)':/g)) {
    assert.doesNotMatch(words.en.get(key) ?? '', NOT, key);
    assert.doesNotMatch(words.bn.get(key) ?? '', NOT_BN, key);
  }
});
