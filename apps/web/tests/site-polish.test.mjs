import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { homeBn, homeEn } from '../lib/home-strings.ts';
import { networkBn, networkEn } from '../lib/network-strings.ts';
import { shellBn, shellEn } from '../lib/shell-strings.ts';

/** Site polish (SITE_POLISH_PROMPT.md, 2026-12-16): S1–S4. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const en = { ...homeEn, ...networkEn, ...shellEn };
const bn = { ...homeBn, ...networkBn, ...shellBn };

test('S1: the word under the logo is Seller, Creator or Workstation', () => {
  assert.equal(en['shell.networkTagline'], 'Seller');
  assert.equal(en['shell.creatorTagline'], 'Creator');
  assert.equal(en['shell.workstationTagline'], 'Workstation');
  assert.equal(en['shell.backToNetwork'], '← Seller');
  for (const key of ['shell.networkTagline', 'shell.creatorTagline', 'shell.backToNetwork', 'shell.appCreator']) assert.ok(bn[key], key);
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
