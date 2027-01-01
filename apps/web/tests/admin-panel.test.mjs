import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { FLAG_KEYS, flagHelp } from '../lib/admin-flags.ts';
import { age, currentPage, MENU, menuFor, QUEUES } from '../lib/admin-menu.ts';
import { checksOf, fullNumber } from '../lib/admin-withdrawals.ts';

const at = (path) => new URL(path, import.meta.url);
const read = (path) => readFileSync(at(path), 'utf8');
const pages = MENU.flatMap((group) => group.pages);

test('every page of the menu exists, once, and every page of the panel is in the menu or under one', () => {
  const names = pages.map(({ page }) => page);
  assert.equal(new Set(names).size, names.length);
  for (const name of names) assert.ok(existsSync(at(`../app/admin${name === '/' ? '' : name}/page.tsx`)), name);
  const files = readdirSync(at('../app/admin'), { recursive: true })
    .map((file) => String(file).replace(/\\/g, '/'))
    .filter((file) => file.endsWith('page.tsx'));
  for (const file of files) {
    const path = `/${file.replace(/\/?page\.tsx$/, '')}`;
    assert.notEqual(currentPage(path), null, path);
  }
});

test('every queue opens a page of the menu, and that page counts it', () => {
  for (const [key, { page }] of Object.entries(QUEUES)) {
    assert.ok(pages.find((one) => one.page === page)?.waits?.includes(key), key);
  }
  // The first page breaks on a queue it does not know: every one the API sends is here.
  const sent = [...read('../../../backend/app/admin/home.py').matchAll(/^ {4}\(\r?\n {8}"(\w+)",\r?\n {8}AdminPermission/gm)].map((m) => m[1]);
  assert.ok(sent.length >= 10 && sent.includes('reviews'), sent.join());
  for (const key of sent) assert.ok(QUEUES[key], key);
});

test('withdrawals sent by hand: what to check, and no number before somebody asks', () => {
  const row = { name_check: 'MATCH', sent_before: 9, method_changed_at: null, method: 'BKASH' };
  assert.deepEqual(checksOf(row).map(({ text }) => text), ['Name matches', '9 sent before']);
  assert.deepEqual(
    checksOf({ ...row, name_check: 'DIFFERENT', sent_before: 0, method_changed_at: '2026-12-30T00:00:00Z' }).map(({ tone, text }) => `${tone}: ${text}`),
    ['warn: Name is different', 'neutral: First withdrawal', 'warn: Number changed lately'],
  );
  assert.equal(checksOf({ ...row, name_check: 'NOT_SAVED' })[0].tone, 'neutral');
  assert.equal(fullNumber({ kind: 'NAGAD', number: '01700000098' }), '01700000098');
  assert.equal(fullNumber({ kind: 'BANK', account_number: '123456', account_name: 'Test', bank_name: 'Bank', branch: 'Dhaka' }), '123456, Test, Bank, Dhaka');
  const page = read('../components/admin/Withdrawals.tsx');
  // The sum the person confirms is the sum the API checks again.
  assert.match(page, /tick=\{`I sent exactly \$\{taka\(row\.send_paisa\)\}/);
  assert.match(page, /reference, sent_paisa: row\.send_paisa/);
  assert.match(page, /This look was logged/);
  // The API says who may send: a shared key sees the list without the buttons.
  assert.match(page, /const canSend = desk\.data\?\.can_send \?\? false;/);
});

test('the menu asks for permissions the API knows, and hides what a person may not open', () => {
  const known = read('../../../backend/app/admin/models.py');
  for (const { page, needs } of pages) if (needs) assert.ok(known.includes(`"${needs}"`), page);
  assert.deepEqual(menuFor(() => false).map(({ name }) => name), ['Home']);
  const support = menuFor((need) => need === 'admin.support_case_write');
  assert.deepEqual(support.map(({ name }) => name), ['Home', 'Support']);
});

test('the longest path wins, so one page is marked', () => {
  assert.equal(currentPage('/'), '/');
  assert.equal(currentPage('/promotions/review'), '/promotions/review');
  assert.equal(currentPage('/promotions/abc'), '/promotions');
  assert.equal(currentPage('/shops/one/'), '/shops');
  assert.equal(currentPage('/nothing'), null);
});

test('how long something waits is said in one unit', () => {
  const now = Date.parse('2026-12-23T12:00:00Z');
  assert.equal(age('2026-12-23T11:15:00Z', now), '45 min');
  assert.equal(age('2026-12-22T00:00:00Z', now), '36 h');
  assert.equal(age('2026-12-20T12:00:00Z', now), '3 days');
  assert.equal(age(null, now), '');
});

test('every flag of the API has one plain line, and no line is for a flag that is gone', () => {
  const source = read('../../../backend/app/common/feature_flags.py');
  const body = source.slice(source.indexOf('class FlagKey'));
  const keys = [...body.slice(0, body.search(/\n\S/)).matchAll(/^ {4}[A-Z0-9_]+ = "([a-z0-9_]+)"/gm)].map(([, key]) => key);
  assert.ok(keys.length > 50);
  assert.deepEqual([...FLAG_KEYS].sort(), [...keys].sort());
  assert.equal(flagHelp('something_new').group, 'New');
});

test('a stored key is never shown again, and every decision says what it does first', () => {
  const providers = read('../app/admin/providers/page.tsx');
  assert.match(providers, /type="password" autoComplete="new-password"/);
  assert.match(providers, /\(empty keeps the old one\)/);
  for (const page of ['disputes/one', 'hire-disputes', 'commissions', 'moderation', 'view-flags', 'repairs', 'intake']) {
    const text = read(`../app/admin/${page}/page.tsx`);
    const asks = (text.match(/<ReasonAction/g) ?? []).length;
    assert.ok(asks > 0, page);
    assert.equal((text.match(/\bwarn=/g) ?? []).length, asks, page);
  }
});

test('a live deal can be taken down and a plan lowered or stopped, each saying what it does first', () => {
  const shop = read('../app/admin/shops/one/page.tsx');
  for (const id of ['listing-take-down', 'plan-lower', 'plan-stop']) {
    const action = shop.split('<ReasonAction').find((part) => part.includes(`testId="${id}"`));
    assert.ok(action?.includes('warn='), id);
  }
  // What Google Play or bKash charges for has no button here.
  assert.match(shop, /provider !== 'manual_admin'/);
});
