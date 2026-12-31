import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { DUE_STATES, HISTORY_STATES, PAY_METHODS, paidLine, paidRef } from '../lib/market-money.ts';

/** Round 2 F4: the Network pages that did not work yet (D6–D10, SPEC.md). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('Payments: Due now · History · Fees · Disputes; due is what the shop still pays', async () => {
  const page = await read('../app/(app)/(seller)/creators/money/page.tsx');
  for (const key of ['due', 'history', 'fees', 'disputes']) assert.match(page, new RegExp(`key: '${key}', label: 'pay\\.tab\\.${key}'`));
  assert.match(page, /states=\{DUE_STATES\}[\s\S]*expanded/);
  assert.match(page, /states=\{HISTORY_STATES\}/);
  assert.match(page, /<FeeInvoicesCard \/>/);
  assert.match(page, /<DisputesView/);
  assert.deepEqual([...DUE_STATES], ['OPEN', 'OVERDUE']);
  assert.deepEqual([...HISTORY_STATES], ['PAID_MARKED', 'SETTLED', 'DISPUTED']);
});

test('"Mark as paid" asks how and the reference, and both fit the 40-character TrxID', async () => {
  assert.deepEqual([...PAY_METHODS], ['BKASH', 'NAGAD', 'ROCKET', 'BANK', 'CASH']);
  assert.equal(paidRef('BKASH', '  8N7A2X  '), 'bKash 8N7A2X');
  assert.equal(paidRef('CASH', ''), 'Cash');
  assert.equal(paidRef('', ''), null);
  assert.equal(paidRef('BANK', 'x'.repeat(80)).length, 40);
  // The creator checks the TrxID against the SMS, so how it was paid stands apart from it.
  assert.equal(paidLine('bKash 8N7A2X'), 'bKash · TrxID: 8N7A2X');
  assert.equal(paidLine('Cash'), 'Cash');
  assert.equal(paidLine('8N7A2X'), 'TrxID: 8N7A2X');
  assert.equal(paidLine('BKASH8N7A2X'), 'TrxID: BKASH8N7A2X');
  const views = await read('../components/market/MoneyViews.tsx');
  assert.match(views, /data-testid="statement-pay-method"/);
  assert.match(views, /disabled=\{busy \|\| !method\}/);
  assert.match(views, /trx_ref: paidRef\(method, trx\)/);
  const api = await read('../../../backend/app/api/v1/market_money.py');
  assert.match(api, /trx_ref: str \| None = Field\(default=None, max_length=40\)/);
});

test('Messages: one two-pane inbox for Network and Studio, with the deal or hire context', async () => {
  const inbox = await read('../components/market/DealInbox.tsx');
  assert.match(inbox, /className="inbox" data-open=/);
  assert.match(inbox, /className="inbox__list card"/);
  assert.match(inbox, /className="inbox__pane"/);
  assert.match(inbox, /data-testid="inbox-context"/);
  assert.match(inbox, /`\$\{seller \? '\/creators\/hires' : '\/studio\/hires'\}\/\$\{thread\.hire_id\}`/);
  assert.match(inbox, /data-unread=\{thread\.unread > 0\}/);
  assert.match(inbox, /const deal = !data\?\.thread\.hire_id;/);
  assert.match(inbox, /t\(seller \? 'inbox\.emptySeller' : 'inbox\.emptyCreator'\)/);
  for (const page of ['../app/(app)/(seller)/creators/inbox/page.tsx', '../app/(app)/(studio)/studio/inbox/page.tsx']) {
    assert.match(await read(page), /<DealInbox base=/);
  }
  const css = await read('../app/globals.css');
  assert.match(css, /\.inbox\[data-open='true'\] \.inbox__list,\n  \.inbox\[data-open='false'\] \.inbox__pane \{\n    display: none;/);
});

test('Campaigns and Hires: useful empty states and a way to start; Payments has its own gate copy', async () => {
  const hires = await read('../components/hire/HireList.tsx');
  assert.match(hires, /hires\.emptySeller/);
  assert.match(hires, /href="\/creators\/campaigns\/new"/);
  assert.match(await read('../components/seller/work/SellerWork.tsx'), /data-testid="hires-find"/);
  assert.match(await read('../components/seller/work/Briefs.tsx'), /campaigns\.emptyHint/);
  const layout = await read('../app/(app)/(seller)/creators/layout.tsx');
  assert.match(layout, /path\.startsWith\('\/creators\/money'\)\) return \{ screen: 'payments'/);
  assert.match(layout, /path\.startsWith\('\/creators\/settings'\)/);
  assert.match(await read('../components/network/Access.tsx'), /payments: \{ page: 'nav\.payments'/);
});

test('Orders: "Add an order" opens the form', async () => {
  const page = await read('../app/(app)/(seller)/creators/orders/page.tsx');
  assert.match(page, /href="\/creators\/orders\?add=1" data-testid="orders-add"/);
  const orders = await read('../components/network/CreatorOrders.tsx');
  assert.match(orders, /useSearchParams\(\)\?\.get\('add'\) === '1'/);
  assert.match(orders, /router\.replace\('\/creators\/orders'/);
});

test('The shop page offers the network categories; the Studio Brands page shows the profile', async () => {
  const profile = await read('../app/(app)/(seller)/creators/shop-profile/page.tsx');
  const part = await read('../components/seller/shop/EditPart.tsx');
  assert.match(part, /<option key=\{item\.slug\} value=\{item\.slug\}>/);
  assert.match(part, /useApi<[^>]+>\('\/market\/categories'\)/);
  const brands = await read('../app/(app)/(studio)/studio/brands/page.tsx');
  assert.match(brands, /brand\.logo_url/);
  assert.match(brands, /<ShopProfile shop=/);
  // Marketplace V2: the shop looks at the same page, from its own read.
  assert.match(profile, /useApi<PublicShop>\('\/network\/my-shop'\)/);
  assert.match(await read('../components/seller/shop/ShopPage.tsx'), /<ShopProfile shop=\{shop\.data\} preview card \/>/);
  assert.match(profile, /<ShopProfile shop=\{shop\.data\} preview \/>/);
});
