import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { mock, test } from 'node:test';

import { codeText } from '../lib/words.ts';

/** Q-6: the running logo in place of circles, blank waits and "Loading…", and the leftovers. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

// Just enough of a page for lib/logo-loader.ts: elements, a body and an address.
const body = [];
const element = () => ({
  dataset: {},
  style: {},
  setAttribute() {},
  append() {},
  remove() {
    body.splice(body.indexOf(this), 1);
  },
});
globalThis.document = { createElement: element, querySelector: () => null, body: { append: (node) => body.push(node) }, activeElement: null };
globalThis.window = { location: { href: 'https://www.ecomsbd.com/home', origin: 'https://www.ecomsbd.com', pathname: '/home', search: '' }, localStorage: { getItem: () => 'bn' } };

const loader = await import('../lib/logo-loader.ts');
const shown = () => body.length === 1;

test('a quick answer never shows the logo; a slow one does, and it never flickers', () => {
  mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'] });
  let done = loader.holdLoader();
  mock.timers.tick(loader.SHOW_AFTER_MS - 10);
  done();
  mock.timers.tick(1000);
  assert.ok(!shown());

  done = loader.holdLoader();
  mock.timers.tick(loader.SHOW_AFTER_MS);
  assert.ok(shown());
  done();
  done(); // twice is once
  mock.timers.tick(loader.SHOW_AT_LEAST_MS - 10);
  assert.ok(shown());
  mock.timers.tick(10);
  assert.ok(!shown());
  mock.timers.reset();
});

test('a page change holds the logo until the address changes', () => {
  mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'] });
  loader.navigationStarted('/home'); // the same page
  mock.timers.tick(1000);
  assert.ok(!shown());
  loader.navigationStarted('/orders');
  mock.timers.tick(3000);
  assert.ok(shown());
  window.location = { ...window.location, href: 'https://www.ecomsbd.com/orders', pathname: '/orders' };
  mock.timers.tick(1000);
  assert.ok(!shown());
  // One that never arrives lets go by itself.
  loader.navigationStarted('/never');
  mock.timers.tick(loader.GIVE_UP_MS + 1000);
  assert.ok(!shown());
  mock.timers.reset();
});

test('the page’s own logo wins over the card, and side panels do not bring the card back', () => {
  mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'] });
  loader.navigationStarted('/money');
  window.location = { ...window.location, href: 'https://www.ecomsbd.com/money', pathname: '/money' };
  const open = loader.holdForRead('/money/summary', 'a', null);
  mock.timers.tick(1000);
  assert.ok(shown(), 'no mark on the page: the card says it is loading');
  loader.setMarksOnPage(1);
  assert.ok(!shown(), 'handed over at once');
  loader.setMarksOnPage(0);
  mock.timers.tick(1000);
  assert.ok(!shown());
  open();
  mock.timers.reset();
});

test('a changed filter shows it; a timed refresh, a background read and typing do not', () => {
  mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'] });
  const slow = (...args) => {
    const done = loader.holdForRead(...args);
    mock.timers.tick(1000);
    const was = shown();
    done();
    mock.timers.tick(1000);
    return was;
  };
  assert.equal(slow('/orders', '/orders|{"status":"PACKED"}', '/orders|{}'), true);
  assert.equal(slow('/orders', '/orders|{}', '/orders|{}'), false);
  assert.equal(slow('/me', '/me|{}', null), false);
  document.activeElement = { matches: (selector) => selector.startsWith('textarea'), closest: () => null };
  assert.equal(slow('/customers/lookup', 'b', 'a'), false);
  document.activeElement = null;
  assert.ok(loader.isBackgroundWrite('/discovery/events'));
  assert.ok(loader.isBackgroundWrite('/notifications/read-all'));
  assert.ok(!loader.isBackgroundWrite('/orders'));
  mock.timers.reset();
});

test('every loading spot uses it, on the app and on the public site', () => {
  assert.ok(existsSync(new URL('../public/brand/logo-mark.png', import.meta.url)));
  assert.match(read('instrumentation-client.ts'), /onRouterTransitionStart/);
  assert.match(read('lib/api.ts'), /isBackgroundWrite\(path\) \? \(\) => undefined : holdLoader\(\)/);
  const ui = read('components/ui.tsx');
  assert.equal(ui.match(/<LoadingMark \/>/g).length, 2, 'placeholder blocks and tables');
  assert.match(read('app/(network)/shells.tsx'), /<LogoLoader/);
  assert.match(read('app/c/[token]/page.tsx'), /<LogoLoader/);
  const css = read('app/globals.css');
  assert.match(css, /@keyframes logo-hop/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{\s*\.logorun__mark/);
});

test('codes read as words in both languages', () => {
  assert.equal(codeText('womens-fashion', 'bn'), 'মেয়েদের ফ্যাশন');
  assert.equal(codeText('ACTIVE', 'bn'), 'চালু');
  assert.equal(codeText('CSV_IMPORT', 'en'), 'CSV import');
  assert.equal(codeText('SOME_NEW_THING', 'bn'), 'some new thing');
  assert.equal(codeText('new-category', 'en'), 'new category');
  assert.equal(codeText(null, 'en'), '');
  // The deal categories are the server's.
  const yaml = readFileSync(new URL('../../../backend/app/market/taxonomy.yaml', import.meta.url), 'utf8');
  const live = yaml.slice(0, yaml.indexOf('# --- prohibited'));
  const rows = [...live.matchAll(/- slug: (\S+)\s+name_en: (.+?)\r?\n\s+name_bn: (.+?)\r?\n/g)];
  assert.ok(rows.length >= 10);
  for (const [, slug, en, bn] of rows) {
    assert.equal(codeText(slug, 'en'), en);
    assert.equal(codeText(slug, 'bn'), bn);
  }
});

test('leftovers: one disputes card, a gone deal has no retry, closed platforms have no form', () => {
  const money = read('components/market/MoneyViews.tsx');
  assert.equal(money.match(/dispute\.off/g).length, 1);
  for (const page of ['app/(app)/(studio)/studio/disputes/page.tsx', 'app/(app)/(seller)/creators/disputes/page.tsx']) {
    assert.doesNotMatch(read(page), /disputes_enabled \?\? false/);
  }
  assert.match(read('app/(app)/(studio)/studio/deals/[slug]/page.tsx'), /status === 404 \? \([\s\S]{0,200}ld\.gone/);
  assert.equal(read('app/(app)/(studio)/studio/channels/page.tsx').match(/\{closed \?\? \(/g).length, 2);
});
