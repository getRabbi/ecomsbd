import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { homeBn, homeEn } from '../lib/home-strings.ts';
import { networkBn, networkEn } from '../lib/network-strings.ts';
import { networkScreenBn, networkScreenEn } from '../lib/network-screen-strings.ts';
import { shellBn, shellEn } from '../lib/shell-strings.ts';
import { siteCopy } from '../lib/site-copy.ts';

/** Site polish (SITE_POLISH_PROMPT.md, 2026-12-16): S1–S4. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const en = { ...homeEn, ...networkEn, ...networkScreenEn, ...shellEn };
const bn = { ...homeBn, ...networkBn, ...networkScreenBn, ...shellBn };
const siteCopyEn = siteCopy.en;

test('S1: the word under the logo is Seller, Creator or Workstation', () => {
  assert.equal(en['shell.networkTagline'], 'Seller');
  assert.equal(en['shell.creatorTagline'], 'Creator');
  assert.equal(en['shell.workstationTagline'], 'Workstation');
  assert.equal(en['shell.backToNetwork'], 'Back to creators');
  for (const key of ['shell.networkTagline', 'shell.creatorTagline', 'shell.backToNetwork']) assert.ok(bn[key], key);
  const shell = read('components/shell.tsx');
  assert.match(shell, /<span className="sidebar__name">\{t\('app\.name'\)\}<\/span>/);
  assert.match(shell, /shell\.creatorTagline/);
});

test('S1: the tab title is "<Page> · ecomsbd <App>", on the server before any JS', () => {
  for (const [group, name] of [['seller', 'Seller'], ['studio', 'Creator'], ['workstation', 'Workstation']]) {
    const layout = read(`app/(app)/(${group})/layout.tsx`);
    assert.doesNotMatch(layout, /'use client'/, group);
    assert.match(layout, new RegExp(`template: '%s · ecomsbd ${name}'`), group);
    assert.match(layout, new RegExp(`default: 'ecomsbd ${name}'`), group);
  }
  assert.match(read('app/layout.tsx'), /title: 'ecomsbd',/);
  const shell = read('components/shell.tsx');
  assert.match(shell, /const want = tabPage \? `\$\{t\(tabPage\)\} · \$\{appTitle\}` : appTitle;/);
  assert.equal(en['shell.tab.network'], 'ecomsbd Seller');
  assert.equal(bn['shell.tab.network'], 'ecomsbd সেলার');
});

test('S2: phone navigation: five bottom tabs, a real drawer, 44 px targets, table cards', () => {
  const shell = read('components/shell.tsx');
  assert.match(shell, /narrow && app !== 'workstation' \? <BottomTabs/);
  assert.match(shell, /inert=\{drawer === 'closed'\}/);
  assert.match(shell, /data-testid="drawer-close"/);
  assert.match(shell, /html\.style\.overflow = 'hidden'/);
  assert.match(shell, /const navOpen = navOpenAt !== null && navOpenAt === pathname;/);
  for (const href of ['/home', '/creators/explore', '/creators/work', '/creators/orders', '/creators/money', '/studio', '/studio/opportunities', '/studio/work', '/studio/earnings']) {
    assert.ok(shell.includes(`{ href: '${href}'`), href);
  }
  const css = read('app/globals.css');
  assert.match(css, /\.bottomtabs__tab \{[^}]*min-height: 56px;/);
  assert.match(css, /\.table--cards td\[data-label\]::before/);
  assert.match(css, /env\(safe-area-inset-bottom\)/);
  assert.match(read('components/DataTable.tsx'), /data-label=\{column\.header\}/);
  assert.match(read('app/layout.tsx'), /viewportFit: 'cover'/);
  for (const key of ['nav.close', 'nav.tabs']) assert.ok(en[key] && bn[key], key);
});

test('S3: Home shows its own skeleton and retry, never a lie while loading', () => {
  const home = read('components/seller/home/SellerHome.tsx');
  assert.match(home, /asks && !data && !home\.error \? \(/);
  assert.match(home, /<Holding height=\{350\} label=/);
  assert.match(home, /onRetry=\{home\.reload\}/);
  const feed = read('components/market/SellerFeed.tsx');
  assert.match(feed, /!first\.data && !first\.error \? <CardsOnTheWay \/> : null/);
  assert.match(feed, /hidden=\{!first\.data && !first\.error\}/);
});

test('S5: one empty state, one button set, aligned headers, no blank loading area', () => {
  const ui = read('components/ui.tsx');
  assert.match(ui, /icon = 'inbox'/);
  assert.match(ui, /className="state__icon" aria-hidden="true"/);
  const css = read('app/globals.css');
  const s5 = css.slice(css.indexOf('S5 visual pass'));
  assert.match(s5, /--sp-1: 4px;[\s\S]*--sp-6: 32px;/);
  assert.match(s5, /\.btn \{\s*min-height: 40px;/);
  assert.match(s5, /:is\(\.btn--block, \.btn--lg\) \{\s*min-height: 48px;/);
  assert.match(s5, /@media \(max-width: 599px\)[\s\S]*\.header \{\s*flex-direction: column;/);
  assert.match(s5, /\.state__icon \{/);
  // Payments: the COD note after the tabs and the cards, and a gap between the cards.
  const pay = read('components/seller/money/SellerMoney.tsx');
  assert.ok(pay.indexOf('payments-cod-line') > pay.indexOf('<Bills '));
  assert.match(read('components/market/StudioFeed.tsx'), /!first\.data && !first\.error \? \(/);
});

