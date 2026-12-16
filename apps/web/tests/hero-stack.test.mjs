// Speed run 2: the homepage hero's card stack replaces the phone illustration
// without raising phone LCP. Its cards are drawn in the browser on 561 px and up,
// so the phone HTML stays inside the first round trip (BN 3.07 s before, 3.06 s after).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('the home hero shows the card stack, not the phone illustration', () => {
  const home = read('components/site/SiteHome.tsx');
  assert.match(home, /<HeroStack locale=\{locale\} \/>/);
  assert.doesNotMatch(home, /<HeroObject /);
});

test('the stack cards are a client island drawn only on wide screens', () => {
  const cards = read('components/site/HeroStackCards.tsx');
  assert.match(cards, /^'use client';/);
  assert.match(cards, /'\(min-width: 561px\)'/);
  assert.match(cards, /useSyncExternalStore\(subscribeWide, readWide, \(\) => false\)/);
  assert.match(cards, /aria-hidden="true"/);
  // Only types from the copy module: the whole site copy must not ship to the browser.
  assert.match(cards, /import type \{ siteCopy \} from '@\/lib\/site-copy';/);
});

test('the server half passes only this locale\'s stack copy and formatted amounts', () => {
  const server = read('components/site/HeroStack.tsx');
  assert.doesNotMatch(server, /'use client'/);
  assert.match(server, /<HeroStackCards t=\{siteCopy\[locale\]\.hero\.stack\} amounts=\{amounts\} \/>/);
});
