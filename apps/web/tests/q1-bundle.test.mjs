import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { networkBn, networkEn } from '../lib/network-strings.ts';
import { networkScreenBn, networkScreenEn } from '../lib/network-screen-strings.ts';

/** Q-1 item 4: first-load JS (screen strings split off, Orders tab and courier booking lazy). */

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const read = (path) => readFileSync(join(ROOT, path), 'utf8');
const SCREEN_KEY = /['`](sh|ea|sp|st|dt|empty)\.[a-zA-Z$]/;
// Key literals only (typed as StringKey, translated by the page that imports the register).
const KEY_TABLES = new Set(['lib/network-screen-strings.ts', 'lib/seller-overview.ts']);

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (name === 'node_modules' || name.startsWith('.')) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.(ts|tsx)$/.test(name)) out.push(relative(ROOT, path).split(sep).join('/'));
  }
  return out;
}

test('the screen strings are their own file, EN and BN in step, none left in the shared one', () => {
  assert.deepEqual(Object.keys(networkScreenBn).sort(), Object.keys(networkScreenEn).sort());
  assert.ok(Object.keys(networkScreenEn).length >= 150);
  for (const key of Object.keys(networkEn)) assert.ok(!/^(sh|ea|sp|st|dt|empty)\./.test(key), key);
  assert.deepEqual(Object.keys(networkBn).sort(), Object.keys(networkEn).sort());
});

test('every file that uses a screen string imports the register, and only Seller/Studio screens do', () => {
  const users = ['app', 'components', 'lib']
    .flatMap((dir) => walk(join(ROOT, dir)))
    .filter((file) => !KEY_TABLES.has(file) && SCREEN_KEY.test(read(file)));
  assert.ok(users.length >= 10, users.join(', '));
  for (const file of users) {
    assert.ok(read(file).includes("import '@/lib/network-screen-register';"), `${file} uses a screen string without the register`);
    assert.ok(
      file.startsWith('components/') || file.startsWith('app/(app)/(seller)/') || file.startsWith('app/(app)/(studio)/'),
      `${file}: screen strings outside the Seller and Studio apps`,
    );
  }
});

test('the Orders tab on /creators/deals and its courier booking load on demand', () => {
  const page = read('app/(app)/(seller)/creators/deals/page.tsx');
  assert.match(page, /const CreatorOrders = dynamic\(\(\) => import\('@\/components\/network\/CreatorOrders'\)/);
  assert.ok(!page.includes("import { CreatorOrders }"));
  const orders = read('components/network/CreatorOrders.tsx');
  assert.match(orders, /const CourierBooking = dynamic\(\(\) => import\('@\/components\/OrderPanel'\)/);
  assert.match(orders, /import type \{ OrderDetail as PanelOrder \} from '@\/components\/OrderPanel';/);
});
