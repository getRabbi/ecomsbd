import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { NETWORK_NAV, visibleNav } from '../lib/nav.ts';
import { newSellerHref, oldSellerRedirects } from '../old-routes.mjs';
import { sellerTab } from '../lib/seller-work.ts';
import { sellerBn, sellerEn } from '../lib/seller-strings.ts';

/** The seller's app, final (docs/build/PROGRESS_SELLER_FINAL.md). */
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

/** What the routing layer answers for an old address, as Next applies `redirects()`. */
function redirected(href) {
  const [path, query = ''] = href.split('?');
  const params = new URLSearchParams(query);
  const rule = oldSellerRedirects().find((r) => r.source === path && (r.has ?? []).every((h) => params.get(h.key) === h.value));
  if (!rule) return null;
  const [to, own = ''] = rule.destination.split('?');
  const all = new URLSearchParams(query);
  for (const [key, value] of new URLSearchParams(own)) all.set(key, value);
  return { to, query: Object.fromEntries(all) };
}

test('D1: every old address lands on its new page and keeps its query', () => {
  for (const [old, to, query] of [
    ['/creators', '/creators/explore', {}],
    ['/creators/discover?q=nabil', '/creators/explore', { q: 'nabil' }],
    ['/creators/deals', '/creators/work', { tab: 'products' }],
    ['/creators/deals?tab=orders&creator=ab&add=1', '/creators/orders', { tab: 'orders', creator: 'ab', add: '1' }],
    ['/creators/contracts?reviews=c1', '/creators/work', { tab: 'products', show: 'creators', reviews: 'c1' }],
    ['/creators/applications?invite=maya', '/creators/work', { tab: 'requests', invite: 'maya' }],
    ['/creators/hires', '/creators/work', { tab: 'jobs' }],
    ['/creators/campaigns', '/creators/work', { tab: 'jobs', show: 'briefs' }],
    ['/creators/reviews', '/creators/shop-profile', { show: 'reviews' }],
    ['/creators/disputes?commission=c9', '/creators/money', { tab: 'disputes', commission: 'c9' }],
  ]) {
    assert.deepEqual(redirected(old), { to, query }, old);
  }
  // One product, one job, one brief and their forms keep their address.
  for (const own of ['/creators/deals/new', '/creators/deals/abc', '/creators/hires/abc', '/creators/campaigns/new', '/creators/money']) assert.equal(redirected(own), null, own);
  for (const rule of oldSellerRedirects()) assert.equal(rule.permanent, false, rule.source);
});

test('D1: links made in the browser follow the same table', () => {
  assert.equal(newSellerHref('/creators/deals?tab=orders&add=1'), '/creators/orders?add=1');
  assert.equal(newSellerHref('/creators/contracts?reviews=c1'), '/creators/work?tab=products&show=creators&reviews=c1');
  assert.equal(newSellerHref('/creators/deals/abc'), '/creators/deals/abc');
  assert.equal(newSellerHref('/orders'), '/orders');
});

test('D1: four groups, nine items, whatever the role may do; numbers only where something waits (D3)', () => {
  const shown = visibleNav(NETWORK_NAV, new Set());
  assert.deepEqual(shown.map((group) => group.items.length), [2, 3, 2, 2]);
  assert.deepEqual(shown.flatMap((group) => group.items).filter((item) => item.count).map((item) => [item.href, item.count]), [
    ['/creators/work', 'work'],
    ['/creators/inbox', 'messages'],
    ['/creators/money', 'payments'],
  ]);
});

test('M1: a phone has five tabs at the bottom, no side menu, and messages with the shop on top', () => {
  const shell = src('components/shell.tsx');
  assert.match(shell, /narrow && app === 'network' \? null : \(\s*<Sidebar/);
  assert.match(shell, /seller && narrow\) \{\s*return \(\s*<header className="topbar phonebar">/);
  assert.match(shell, /href="\/creators\/inbox" className="iconbtn"/);
  assert.doesNotMatch(shell, /bottom-more/);
  const css = src('app/globals.css');
  assert.match(css, /\[data-app='studio'\], \[data-persona='seller'\]\):has\(input:focus/);
});

test('the shop is orange with white text; the Studio keeps its own tokens', () => {
  const css = src('app/globals.css');
  const seller = css.slice(css.indexOf("the seller's app, final"));
  assert.match(seller, /--brand: #cf3800;/);
  assert.match(seller, /--on-brand: #fff;/);
  assert.ok(!/data-app='studio'\][^{]*\{[^}]*#cf3800/.test(css));
  assert.match(css, /--studio: #6544ed;/);
});

test('Work opens on the jobs, and on the products while a shop has none (D9)', () => {
  assert.equal(sellerTab(null, true), 'jobs');
  assert.equal(sellerTab(null, false), 'products');
  assert.equal(sellerTab('jobs', false), 'products');
  assert.equal(sellerTab('finished', false), 'products');
  assert.equal(sellerTab('requests', false), 'requests');
  assert.equal(sellerTab('x', true), 'jobs');
});

test('every new sentence is there in both languages', () => {
  assert.deepEqual(Object.keys(sellerBn).sort(), Object.keys(sellerEn).sort());
  for (const [key, text] of Object.entries(sellerBn)) {
    assert.ok(text.trim(), key);
    // `{n|one|many}` only picks the word (Bangla has one form), and a name may be left out of
    // a short button. A sum, a day or a count never is, and nothing stands there unfilled.
    const holes = (value) => new Set([...value.matchAll(/\{(\w+)\}/g)].map((m) => m[1]));
    const [en, bn] = [holes(sellerEn[key]), holes(text)];
    assert.deepEqual([...bn].filter((hole) => !en.has(hole)), [], key);
    assert.deepEqual([...en].filter((hole) => !bn.has(hole) && hole !== 'name'), [], key);
  }
});

test("the seller's styles come after the Studio's, and a name means one thing", () => {
  const files = (dir) => readdirSync(new URL(dir, import.meta.url), { withFileTypes: true }).flatMap((entry) => (entry.isDirectory() ? files(`${dir}${entry.name}/`) : [`${dir}${entry.name}`]));
  const users = ['../components/', '../app/'].flatMap(files).filter((file) => file.endsWith('.tsx')).map((file) => [file, readFileSync(new URL(file, import.meta.url), 'utf8')]).filter(([, text]) => /seller\.css'/.test(text));
  assert.ok(users.length > 10);
  // A page whose first import is the seller's file would load it first, and `.sf-card` would win over `.sl-job`.
  for (const [file, text] of users) assert.match(text, /import '@\/components\/studio\/studio\.css';\r?\nimport '[^']*seller\.css';/, file);
  const css = readFileSync(new URL('../components/seller/seller.css', import.meta.url), 'utf8');
  const names = [...css.matchAll(/^(\.sl-[\w-]+) \{/gm)].map((match) => match[1]);
  assert.deepEqual(names.filter((name, i) => names.indexOf(name) !== i), []);
});
