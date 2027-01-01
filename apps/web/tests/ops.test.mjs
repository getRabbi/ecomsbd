import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import { LIVE_COURIERS, bookingCouriers, bookingItemMessage, courierName, defaultCourierOptions, verifiedCapabilities } from '../lib/couriers.ts';
import { activeHref, NAV, QUICK_ACTIONS, TOOLS, allowed } from '../lib/nav.ts';
import { STATUS_MOVES, isEditable, newClientId, paisaToTaka, pastePrefill, takaToPaisa } from '../lib/orders.ts';
import { opsBn, opsEn } from '../lib/ops-strings.ts';
import { permissionLabel } from '../lib/permissions.ts';
import { navPath } from '../lib/personas.ts';

test('taka typed by a seller becomes integer paisa with no float in between', () => {
  assert.equal(takaToPaisa('1250'), 125000);
  assert.equal(takaToPaisa('1,250.5'), 125050);
  assert.equal(takaToPaisa('0.05'), 5);
  assert.equal(takaToPaisa(' 99.99 '), 9999);
  for (const bad of ['', 'abc', '1.234', '-5', '1e3', '12.']) {
    assert.equal(takaToPaisa(bad), null, bad);
  }
  assert.equal(paisaToTaka(125050), '1250.50');
  assert.equal(paisaToTaka(125000), '1250');
  assert.equal(paisaToTaka(null), '');
});

test('status buttons mirror the backend transitions and never offer fulfilment by hand', () => {
  assert.deepEqual(STATUS_MOVES.DRAFT, ['CONFIRMED', 'CANCELLED']);
  assert.deepEqual(STATUS_MOVES.CONFIRMED, ['PACKED', 'CANCELLED']);
  assert.ok(!Object.values(STATUS_MOVES).flat().includes('FULFILLMENT_STARTED'));
  assert.ok(!Object.values(STATUS_MOVES).flat().includes('COMPLETED'));
  assert.equal(STATUS_MOVES.COMPLETED, undefined);
  assert.ok(isEditable('PACKED'));
  assert.ok(!isEditable('FULFILLMENT_STARTED'));
});

test('client ids are UUIDs the API accepts', () => {
  assert.match(newClientId(), /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);
});

test('the sidebar lights only the most specific destination', () => {
  const hrefs = NAV.flatMap((group) => group.items.map((item) => item.href));
  const lit = (path) => activeHref(navPath(path), hrefs);
  assert.deepEqual(['/money', '/money/payouts', '/dashboard', '/orders'].map(lit), ['/money', '/money', '/dashboard', '/orders']);
  // Seller final (D21): a tool lights "More tools", never "Today" as well.
  assert.deepEqual(['/procurement/suppliers', '/expenses', '/settings/sms', '/dashboard/tools'].map(lit), Array(4).fill('/dashboard/tools'));
  const tools = TOOLS.flatMap((group) => group.items.map((item) => item.href));
  assert.equal(activeHref('/procurement/suppliers', tools), '/procurement');
  assert.ok(hrefs.includes('/inbox') && tools.includes('/expenses'));
});

test('quick actions for daily work follow permissions', () => {
  const operator = new Set(['order.view', 'order.write', 'order.book', 'product.view', 'inventory.adjust', 'customer.view']);
  const ids = allowed(QUICK_ACTIONS, operator).map((action) => action.id);
  assert.ok(ids.includes('new-order') && ids.includes('paste-order'));
  assert.ok(!ids.includes('expense'), 'no money permission, no expense shortcut');
  assert.ok(!ids.includes('add-product'), 'no product.write, no add-product shortcut');
});

test('couriers stay live and only verified capabilities count', () => {
  assert.deepEqual([...LIVE_COURIERS], ['steadfast', 'pathao', 'redx']);
  assert.equal(courierName('redx'), 'RedX');
  assert.equal(courierName('carrybee'), 'Carrybee');
  const carrybee = { provider: 'carrybee', enabled: true, connect_form: {} };
  assert.deepEqual(defaultCourierOptions([carrybee], null), ['steadfast', 'pathao', 'redx', 'carrybee']);
  assert.deepEqual(defaultCourierOptions([{ ...carrybee, enabled: false }], null), ['steadfast', 'pathao', 'redx']);
  assert.deepEqual(defaultCourierOptions([{ provider: 'manual', enabled: true, connect_form: null }], 'carrybee'), ['steadfast', 'pathao', 'redx', 'carrybee']);
  assert.deepEqual(bookingCouriers(['carrybee', 'manual'], ''), ['carrybee']);
  assert.deepEqual(bookingCouriers([], 'carrybee'), ['steadfast', 'pathao', 'redx', 'carrybee']);
  assert.equal(courierName('manual', 'Own delivery'), 'Own delivery');
  assert.deepEqual(verifiedCapabilities({ booking: 'true', quote: 'unknown', bulk: 'false' }), ['booking']);
});

test('every new English string has a Bangla translation', () => {
  assert.deepEqual(Object.keys(opsBn).sort(), Object.keys(opsEn).sort());
  for (const [key, value] of Object.entries(opsBn)) {
    assert.ok(value.trim().length > 0, key);
  }
});

/** The codes of the backend's `Permission` enum, read from its source. */
function backendPermissions() {
  const source = fs.readFileSync(new URL('../../../backend/app/tenants/roles.py', import.meta.url), 'utf8');
  const lines = source.slice(source.indexOf('class Permission(')).split('\n').slice(1);
  const end = lines.findIndex((line) => /^\S/.test(line));
  return lines
    .slice(0, end)
    .map((line) => line.match(/^\s+[A-Z_]+ = "([a-z_.]+)"/)?.[1])
    .filter(Boolean);
}

test('every backend permission has a Team label in English and Bangla', () => {
  const codes = backendPermissions();
  assert.ok(codes.length >= 20, `read ${codes.length} permissions`);
  const labelled = Object.keys(opsEn)
    .filter((key) => key.startsWith('team.perm.'))
    .map((key) => key.slice('team.perm.'.length));
  assert.deepEqual([...labelled].sort(), [...codes].sort(), 'one label per permission, none for a removed one');
  const tr = (table) => (key) => table[key] ?? key;
  for (const code of codes) {
    assert.notEqual(permissionLabel(code, tr(opsEn)), code, `EN ${code}`);
    assert.notEqual(permissionLabel(code, tr(opsBn)), code, `BN ${code}`);
    assert.match(permissionLabel(code, tr(opsBn)), /[\u0980-\u09FF]/, `BN ${code} is in Bangla`);
  }
  assert.equal(permissionLabel('order.write', tr(opsEn)), 'Create and edit orders');
  assert.equal(permissionLabel('future.permission', tr(opsEn)), 'future.permission', 'an unknown code is shown as it is');
});

function parsed(overrides = {}) {
  return {
    customer_name: 'Rahim',
    phones: ['+8801700000021'],
    selected_phone: '+8801700000021',
    address: 'Mirpur 10, Dhaka',
    items: [{ name: 'Panjabi', quantity: 1, size: null, color: null, unit_price_paisa: null, match: { status: 'MATCHED', unit_price_paisa: 120000 } }],
    cod_amount_paisa: null,
    notes: null,
    confidence: {},
    parser: 'deterministic',
    warnings: [],
    needs_phone_selection: false,
    is_low_confidence: false,
    source_text: 'text',
    ...overrides,
  };
}

test('a paste is prefilled like a chat draft: catalogue price + zone charge, a stated COD kept', () => {
  const catalogue = pastePrefill(
    parsed({ pricing: { cod_amount_paisa: 126000, cod_source: 'CATALOG', delivery_fee_paisa: 6000, warnings: [] } }),
    'text',
  );
  assert.equal(catalogue.items[0].unit_price_paisa, 120000, 'catalogue price fills a price the chat left out');
  assert.equal(catalogue.delivery_fee_paisa, 6000);
  assert.equal(catalogue.cod_amount_paisa, 126000);
  assert.equal(catalogue.channel, 'PASTE_PARSE');

  const stated = pastePrefill(
    parsed({ cod_amount_paisa: 250000, pricing: { cod_amount_paisa: 250000, cod_source: 'CHAT_MISMATCH', delivery_fee_paisa: null, warnings: ['COD_MISMATCH'] } }),
    'text',
  );
  assert.equal(stated.cod_amount_paisa, 250000, 'a COD stated in the chat is never replaced');
  assert.equal(stated.delivery_fee_paisa, null);

  const older = pastePrefill(parsed({ cod_amount_paisa: 120000, items: [{ name: 'X', quantity: 1, size: null, color: null, unit_price_paisa: 120000 }] }), 'text');
  assert.equal(older.cod_amount_paisa, 120000, 'an API without pricing works as before');
  assert.equal(older.delivery_fee_paisa, null);
});

test('a failed booking line uses the server Bangla copy in Bangla', () => {
  const item = {
    order_id: 'o', consignment_id: 'c', merchant_reference: 'CP-1', outcome: 'NOT_BOOKED', tracking_code: null,
    error_code: 'COURIER_CREATE_REFUSED',
    message: 'Steadfast accepts your API key but refused to create this parcel. Nothing was booked.',
    message_bn: 'আপনার API key Steadfast গ্রহণ করে, কিন্তু এই পার্সেল তৈরি করতে দেয়নি। কিছুই বুক হয়নি।',
  };
  assert.equal(bookingItemMessage(item, 'bn'), item.message_bn);
  assert.equal(bookingItemMessage(item, 'en'), item.message);
  assert.equal(bookingItemMessage({ ...item, message_bn: null }, 'bn'), item.message, 'no Bangla copy: the message');
  assert.equal(bookingItemMessage({ ...item, message: null, message_bn: undefined }, 'en'), 'COURIER_CREATE_REFUSED');
});
