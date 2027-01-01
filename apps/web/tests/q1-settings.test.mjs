import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { appSettingsBn, appSettingsEn } from '../lib/app-settings.ts';
import { NEW_SHOP_DAYS, NO_DEAL_FILTERS, filterDeals, isNewShop } from '../lib/listings.ts';

/** Real-user QA Q-1: F5 Settings (name/phone, email, deal defaults, statement note) and L10 "New shops". */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const DAY = 86_400_000;
const NOW = Date.parse('2026-12-17T00:00:00Z');

test('"New shops" keeps deals whose shop first published within 30 days', () => {
  assert.equal(NEW_SHOP_DAYS, 30);
  const fresh = { category: 'kids', display_price_paisa: 100_000, per_delivered_paisa: 10_000, shop_first_published_at: new Date(NOW - 3 * DAY).toISOString() };
  const edge = { ...fresh, shop_first_published_at: new Date(NOW - 30 * DAY).toISOString() };
  const old = { ...fresh, shop_first_published_at: new Date(NOW - 31 * DAY).toISOString() };
  const unknown = { ...fresh, shop_first_published_at: null };
  assert.equal(isNewShop(fresh, NOW), true);
  assert.equal(isNewShop(edge, NOW), true);
  assert.equal(isNewShop(old, NOW), false);
  assert.equal(isNewShop(unknown, NOW), false, 'no date: not shown as new');
  const all = [fresh, edge, old, unknown];
  assert.equal(filterDeals(all, NO_DEAL_FILTERS, NOW).length, 4, 'off by default');
  assert.deepEqual(filterDeals(all, { ...NO_DEAL_FILTERS, newShopsOnly: true }, NOW), [fresh, edge]);
});

test('Opportunities shows the New shops checkbox and counts it as filtering', async () => {
  const feed = await read('../components/market/StudioFeed.tsx');
  assert.match(feed, /checked=\{filters\.newShopsOnly\}/);
  assert.match(feed, /filters\.discountOnly, filters\.newShopsOnly\]\.filter\(Boolean\)\.length/);
  assert.match(feed, /const filtering = active > 0;/);
});

test('Settings: no "Contact support" lines; name, phone and email change; both new deal settings save', async () => {
  for (const key of ['set.support', 'set.supportLink', 'set.nameSupport']) assert.ok(!(key in appSettingsEn), key);
  assert.deepEqual(Object.keys(appSettingsBn).sort(), Object.keys(appSettingsEn).sort());
  const page = await read('../components/AccountParts.tsx');
  assert.ok(page.includes("api.patch('/account/profile', body)"));
  assert.ok(page.includes('getSupabase().auth.updateUser('), 'email goes through the confirm-new-email link');
  assert.match(page, /emailRedirectTo: `\$\{window\.location\.origin\}\$\{backTo\}`/);
  const shop = await read('../components/seller/settings/SellerSettings.tsx');
  assert.match(shop, /change\(\{ default_deal_mode: /);
  assert.match(shop, /change\(\{ payout_note: /);
  assert.match(await read('../components/seller/settings/panels.tsx'), /<ProfileCard backTo="\/creators\/account\?s=account" \/>/);
  assert.match(await read('../components/AppSettings.tsx'), /<ProfileCard backTo=\{`\$\{HREF\}\?s=account`\} \/>\s*<AccountSecurity \/>/);
});

test('the note shows on statements and a fresh listing draft starts from the Deal defaults', async () => {
  const money = await read('../components/market/MoneyViews.tsx');
  assert.match(money, /data\.payout_note \? \(/);
  const wizard = await read('../components/listings/ListingWizard.tsx');
  assert.match(wizard, /fresh\.current = saved === null;/);
  assert.match(wizard, /join: defaults\.default_deal_mode === 'APPROVAL' \? 'APPROVAL' : 'OPEN'/);
});
