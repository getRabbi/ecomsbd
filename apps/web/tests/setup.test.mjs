import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { DISTRICT_BN } from '../lib/district-names.ts';
import { asHandle, followerCount, handleFrom, handleShaped, MAIN_DISTRICTS, setupStep, toggle } from '../lib/setup.ts';
import { setupWords } from '../lib/setup-words.ts';
import { createPayload, initialShopValues } from '../lib/shop-form.ts';

/** S6: the first steps (docs/build/HOMEPAGE_LOGIN_FINAL_PROMPT.md, D25 and D26). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('a shop opens with a name and what it sells; nothing else is asked or sent', async () => {
  assert.deepEqual(createPayload({ ...initialShopValues(null), name: ' Example Shop ', business_category: 'CLOTHING' }), {
    name: 'Example Shop',
    business_category: 'CLOTHING',
  });
  const page = await read('../components/setup/ShopSetupPage.tsx');
  assert.doesNotMatch(page, /pickup_/);
  // Every kind the API knows has a chip.
  const { BUSINESS_CATEGORIES } = await import('../lib/shop-form.ts');
  for (const kind of BUSINESS_CATEGORIES) {
    assert.ok(page.includes(`'${kind}'`), kind);
    assert.ok(setupWords.en.shop.kinds[kind] && setupWords.bn.shop.kinds[kind], kind);
  }
  // Trying again after the second request failed does not open a second shop.
  assert.match(page, /if \(!shop && !made\.current\)/);
});

test('a half-done set-up opens at the first thing missing', async () => {
  assert.deepEqual(['HANDLE', 'NICHES', 'CHANNELS', 'DISTRICTS', 'TERMS', 'DONE'].map(setupStep), [0, 1, 2, 3, 3, null]);
  const steps = await read('../components/setup/CreatorSetup.tsx');
  assert.match(steps, /setupStep\(profile\.next_step\)/);
  // Each screen saves before the next one opens.
  assert.match(steps, /await save\[at\]!\(\);[\s\S]*?setAt\(\(at \+ 1\)/);
  // Home's setup line and the card on Profile lead back into them.
  assert.match(await read('../lib/setup-line.ts'), /key: 'basics',[^}]*href: '\/studio\/setup'/);
  assert.match(await read('../app/(app)/(studio)/studio/profile/page.tsx'), /<SetupCard next=\{data\.next_step\} \/>/);
  // A shop that was started elsewhere gets the same two questions, filled in.
  assert.match(await read('../components/ShopSetup.tsx'), /<ShopSetupPage shop=\{tenant\.data\}/);
});

test('a name is tidied, suggested and checked like the API does it', () => {
  assert.equal(asHandle(' @Rima.Cooks '), 'rima.cooks');
  assert.equal(asHandle('https://ecomsbd.com/@rima'), 'rima');
  assert.equal(asHandle('Rima Cooks'), 'rima.cooks');
  assert.equal(handleFrom('Example Creator'), 'example.creator');
  assert.equal(handleFrom("  D'Souza & Co. "), 'd.souza.co');
  // A name in Bangla letters gives no idea; the person writes one.
  assert.equal(handleFrom('উদাহরণ'), '');
  for (const good of ['abc', 'rima_21', 'a.b.c', 'x'.repeat(24)]) assert.ok(handleShaped(good), good);
  for (const bad of ['ab', 'x'.repeat(25), '.rima', 'rima.', 'ri..ma', 'Rima', 'রিমা', 'ri ma']) assert.ok(!handleShaped(bad), bad);
});

test('a taken name is said at its box, also when somebody was faster than the check', async () => {
  const check = await read('../components/setup/use-handle-check.ts');
  assert.match(check, /PAUSE_MS = 400/);
  assert.match(check, /window\.clearTimeout\(timer\)/);
  // An answer for a name typed before is not shown for the one typed now.
  assert.match(check, /answer\?\.handle === handle \? answer\.state : 'checking'/);
  const steps = await read('../components/setup/CreatorSetup.tsx');
  assert.match(steps, /caught\.details\?\.field === 'handle' \? caught\.details\.reason/);
  assert.match(steps, /setRefused\(\{ handle, state: reason \}\)/);
});

test('topics stop at eight, followers read in both scripts', () => {
  const eight = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'];
  assert.deepEqual(toggle(eight, 'i', 8), eight);
  assert.deepEqual(toggle(eight, 'a', 8), eight.slice(1));
  assert.deepEqual(toggle(['a'], 'b', 8), ['a', 'b']);
  assert.equal(followerCount('12,000'), 12_000);
  assert.equal(followerCount('১২,০০০'), 12_000);
  assert.equal(followerCount(''), 0);
  assert.equal(followerCount('9'.repeat(12)), 100_000_000);
});

test('every district has its Bangla name, the eight cities come first', async () => {
  const list = (await read('../lib/market.ts')).match(/export const DISTRICTS = \[([\s\S]*?)\]/)[1];
  const districts = [...list.matchAll(/'([^']+)'|"([^"]+)"/g)].map((m) => m[1] ?? m[2]);
  assert.equal(districts.length, 64);
  assert.deepEqual(Object.keys(DISTRICT_BN).sort(), [...districts].sort());
  for (const name of MAIN_DISTRICTS) assert.ok(districts.includes(name), name);
});

test('a shop’s invite arrives in the new shop', async () => {
  const arrival = await read('../components/login/arrival.ts');
  assert.match(arrival, /SHOP_CODE_KEY = 'ecomsbd\.shopCode'/);
  const page = await read('../components/setup/ShopSetupPage.tsx');
  // After the shop exists, and before its home opens.
  const order = ["api.post<{ tenant_id: string }>('/tenants'", "onboarding_step: 'COMPLETE'", 'await keepInvite()', 'onDone(made.current)'].map((text) => page.indexOf(text));
  assert.ok(order.every((at, index) => at > 0 && (index === 0 || at > order[index - 1])), String(order));
  assert.match(page, /api\.post\('\/referrals\/apply', \{ code \}\)/);
  // A creator's own invite goes with the new Studio.
  assert.match(await read('../components/setup/CreatorSetup.tsx'), /referrer_handle: ref, invite/);
});

test('the first booking asks where to pick up, once, and saves before it books', async () => {
  const pickup = await read('../components/setup/pickup.tsx');
  assert.match(pickup, /!tenant\.data\.pickup_address_raw\?\.trim\(\) && !saved/);
  assert.match(pickup, /pickup_address: address\.trim\(\), pickup_phone: phone\.trim\(\)/);
  for (const [file, call] of [
    ['../components/OrderPanel.tsx', '/book`'],
    ['../app/(app)/(workstation)/orders/page.tsx', "'/couriers/orders/book-bulk'"],
  ]) {
    const text = await read(file);
    const asked = text.indexOf('if (!(await pickup.ready())) return;');
    assert.ok(asked > 0 && text.indexOf(call, asked) - asked < 200, file);
    assert.match(text, /pickup\.question/, file);
  }
});

test('every sentence of the first steps is there in both languages, with the same blanks', () => {
  const walk = (en, bn, at) => {
    if (typeof en === 'string') {
      assert.equal(typeof bn, 'string', at);
      assert.deepEqual((bn.match(/\{\w+\}/g) ?? []).sort(), (en.match(/\{\w+\}/g) ?? []).sort(), at);
      assert.doesNotMatch(en, /[ঀ-৿]/, at);
      assert.doesNotMatch(bn.replace('01XXXXXXXXX', ''), /[0-9]/, `${at}: Bangla digits`);
      return;
    }
    assert.deepEqual(Object.keys(bn), Object.keys(en), at);
    for (const key of Object.keys(en)) walk(en[key], bn[key], `${at}.${key}`);
  };
  walk(setupWords.en, setupWords.bn, 'words');
});
