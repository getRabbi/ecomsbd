import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { homeBn, homeEn } from '../lib/home-strings.ts';
import { moneyBn, moneyEn } from '../lib/market-money.ts';
import { networkBn, networkEn } from '../lib/network-strings.ts';
import { networkScreenBn, networkScreenEn } from '../lib/network-screen-strings.ts';
import { shellBn, shellEn } from '../lib/shell-strings.ts';
import { siteCopy } from '../lib/site-copy.ts';

const strings = {
  en: { ...homeEn, ...moneyEn, ...networkEn, ...networkScreenEn, ...shellEn },
  bn: { ...homeBn, ...moneyBn, ...networkBn, ...networkScreenBn, ...shellBn },
};

/** UI/copy round (2026-12-15): U1–U11 (U12 is tested in the backend). */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('U1: while a shop switch lands, the shell keeps the target workspace (no wrong-app bounce)', () => {
  const shells = read('components/shells/index.tsx');
  assert.match(shells, /switchingTo/);
  assert.match(shells, /confirmed: false/);
});

test('U3: Home activity leaves out the verification notice; one verification state', () => {
  const lib = read('lib/notifications.ts');
  assert.match(lib, /export function isVerificationNotice/);
  assert.match(lib, /network_access/);
  for (const file of ['components/network/SellerHomeBlocks.tsx', 'components/network/StudioHomeBlocks.tsx']) {
    assert.match(read(file), /activityItems\(/, file);
  }
  for (const locale of ['en', 'bn']) {
    assert.doesNotMatch(strings[locale]['home.earlyHint'], /Ask for access|অ্যাক্সেস চান/, locale);
  }
});

test('U4: commission deals have their own early-access explainer, in both languages', () => {
  const early = read('components/network/EarlyAccess.tsx');
  assert.match(early, /const deals = feature === 'deals'/);
  for (const locale of ['en', 'bn']) {
    for (const key of ['ea.d.promise', 'ea.d.title', 'ea.d.howTitle', 'ea.d.step1.title', 'ea.d.step3.body']) {
      assert.ok(strings[locale][key], `${locale} ${key}`);
    }
  }
  assert.match(read('components/network/Access.tsx'), /export function DealsNotOpen/);
});

test('U5: the search box and the tab title name the app, not "Seller workstation"', () => {
  const shell = read('components/shell.tsx');
  assert.match(shell, /t\(SEARCH_KEY\[app\]\)/);
  assert.match(shell, /const appTitle = t\(TAB_TITLE\[app\]\)/);
  assert.match(shell, /new MutationObserver\(apply\)/);
  assert.doesNotMatch(read('app/layout.tsx'), /Seller workstation/);
  assert.match(strings.en['top.search.network'], /creators/i);
  assert.equal(strings.en['shell.tab.studio'], 'ecomsbd Creator');
  assert.match(read('components/CommandPalette.tsx'), /pal\.placeholder\.network/);
});

test('U6: the apps button does not flip after load; Studio in Your apps; workspaces apart from shops', () => {
  const shell = read('components/shell.tsx');
  assert.match(shell, /const used = me \? me\.workstation_used !== false : seen !== 'no'/);
  assert.match(shell, /data-testid="open-studio"/);
  assert.match(shell, /\['SELLER', 'CREATOR'\] as const\)\.map/);
  assert.match(shell, /can\('settings\.manage'\) && workspaceKind\(current \?\? undefined\) === 'SELLER'/);
});

test('U7: the empty Analytics button is the next step', () => {
  const an = read('components/analytics/SellerAnalytics.tsx');
  assert.match(an, /href=\{steps\[next\]\?\.href/);
  assert.match(an, /next === 0 \? t\('an\.empty\.step0'\)/);
});

test('U8: no "Request early access" for creators; the active chip is a full rule', () => {
  for (const locale of ['en', 'bn']) {
    assert.equal(siteCopy[locale].hero.creator.ctaEarly, undefined, locale);
    assert.ok(siteCopy[locale].faq.join.a, locale);
  }
  assert.doesNotMatch(JSON.stringify(siteCopy.en), /request early access/i);
  const css = read('app/(network)/network.module.css');
  assert.doesNotMatch(css, /composes: chip;/);
  assert.match(css, /\.chipActive,\s*a\.chipActive:link/);
});

test('U9: a header toolbar is flat; "Due now" is said once on Payments', () => {
  assert.match(read('app/globals.css'), /\.header__actions \.toolbar \{\s*padding: 0;\s*border: 0;/);
  assert.notEqual(strings.en['money.dueTitle'], strings.en['pay.tab.due']);
  assert.notEqual(strings.bn['money.dueTitle'], strings.bn['pay.tab.due']);
});

test('U10: below 600 px the language toggle moves into the account menu', () => {
  const css = read('app/globals.css');
  assert.match(css, /@media \(max-width: 599px\) \{\s*\.topbar \{\s*gap: 6px;/);
  assert.match(css, /\.topbar__locale \{\s*display: none;/);
  assert.match(read('components/shell.tsx'), /data-testid="menu-locale"/);
});

test('U11: the dark button restates its fill after the glass .btn rule', () => {
  const css = read('app/globals.css');
  const glass = css.lastIndexOf('.btn--dark {');
  assert.ok(glass > css.indexOf('.btn--dark {'), 'a second .btn--dark rule after the glass one');
  assert.match(css.slice(glass, glass + 200), /background: #000;\s*color: #fff;/);
});
