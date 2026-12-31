import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { PAY_METHODS, paidLine, paidRef } from '../lib/market-money.ts';

/** Round 2 F4: the Network pages that did not work yet (D6–D10, SPEC.md). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('Payments: to pay, all payments, EcomsBD bills; "not received" stands in the page', async () => {
  const page = await read('../components/seller/money/SellerMoney.tsx');
  assert.match(page, /'\/market\/seller-payments'/);
  assert.match(page, /<PaidAll /);
  assert.match(page, /<Bills fee=/);
  assert.match(page, /<Disputes/);
  assert.match(page, /data-testid="payments-cod-line"/);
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
  const form = await read('../components/seller/money/PayForm.tsx');
  assert.match(form, /data-testid="pay-method"/);
  assert.match(form, /onSend\(paidRef\(method, /);
  assert.match(await read('../components/seller/money/PayPanel.tsx'), /mark-paid`[^\n]+\{ trx_ref: reference \}/);
  const api = await read('../../../backend/app/api/v1/market_money.py');
  assert.match(api, /trx_ref: str \| None = Field\(default=None, max_length=40\)/);
});

test('Messages: the list and the talk side by side; on a phone one of them', async () => {
  const studio = await read('../components/market/DealInbox.tsx');
  assert.match(studio, /className="inbox" data-open=/);
  assert.match(studio, /className="inbox__list card"/);
  assert.match(studio, /className="inbox__pane"/);
  assert.match(studio, /<ChatHead thread=/);
  assert.match(studio, /data-unread=\{thread\.unread > 0\}/);
  assert.match(studio, /const deal = !data\?\.thread\.hire_id;/);
  assert.match(await read('../app/(app)/(studio)/studio/inbox/page.tsx'), /<DealInbox \/>/);
  const css = await read('../app/globals.css');
  assert.match(css, /\.inbox\[data-open='true'\] \.inbox__list,\n  \.inbox\[data-open='false'\] \.inbox__pane \{\n    display: none;/);
  // The shop's own: what the two work on stands above the talk.
  assert.match(await read('../app/(app)/(seller)/creators/inbox/page.tsx'), /<SellerMessages \/>/);
  const seller = await read('../components/seller/messages/SellerMessages.tsx');
  assert.match(seller, /sl-chats" data-open=/);
  assert.match(seller, /data-testid="chat-work"/);
  assert.match(seller, /`\/creators\/hires\/\$\{job\.id\}`/);
  assert.match(seller, /data && !data\.thread\.hire_id \?/);
});

test('Jobs: useful empty states and a way to start; Payments has its own gate copy', async () => {
  assert.match(await read('../components/seller/work/Jobs.tsx'), /<Nothing title=/);
  const layout = await read('../app/(app)/(seller)/creators/layout.tsx');
  assert.match(layout, /path\.startsWith\('\/creators\/money'\)\) return 'payments'/);
  assert.match(await read('../components/network/Access.tsx'), /payments: \{ page: 'nav\.payments'/);
});

test('Orders: "Add an order" opens the form', async () => {
  const orders = await read('../components/seller/orders/SellerOrders.tsx');
  assert.match(orders, /data-testid="orders-add"/);
  assert.match(await read('../components/seller/orders/Panels.tsx'), /creator_code: form\.code\.trim\(\)/);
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
