import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { opsBn, opsEn } from '../lib/ops-strings.ts';
import { workstationBn, workstationEn } from '../lib/workstation-strings.ts';

const en = { ...opsEn, ...workstationEn };
const bn = { ...opsBn, ...workstationBn };

// Launch run 13 D2: a courier account whose saved key is rejected
// (NEEDS_RECONNECT) is announced at the top of the Couriers page, in words.
const KEYS = ['cour.reconnectBannerTitle', 'cour.reconnectBannerBody', 'cour.reconnectNamed', 'cour.reconnectAskOwner'];

test('the reconnect banner has words in English and Bangla', () => {
  for (const key of KEYS) {
    for (const table of [en, bn]) {
      assert.ok(table[key] && table[key].trim().length > 0, `${key} has text`);
      assert.ok(!/NEEDS_RECONNECT/.test(table[key]), `${key} shows no raw code`);
    }
  }
  assert.match(en['cour.reconnectBannerTitle'], /\{couriers\}/);
  assert.match(bn['cour.reconnectBannerTitle'], /\{couriers\}/);
  assert.match(en['cour.reconnectNamed'], /\{courier\}/);
  assert.match(bn['cour.reconnectNamed'], /\{courier\}/);
});

test('the Couriers page shows the banner for any account that needs reconnecting', () => {
  const page = readFileSync(new URL('../app/(app)/(workstation)/couriers/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /needs_reconnect\)/);
  assert.match(page, /data-testid="courier-reconnect-banner"/);
  assert.match(page, /role="alert"/);
  // A member who cannot enter keys is told who can, not shown a dead button.
  assert.match(page, /cour\.reconnectAskOwner/);
});

// Launch run 18: the courier accepts the key but refuses to create parcels
// (CREATE_NOT_PERMITTED). Not "reconnect": the key stays; the seller fixes the
// courier panel and presses Check again.
const CREATE_KEYS = [
  'cour.createRefusedBannerTitle',
  'cour.createRefusedBadge',
  'cour.checkAgain',
  'cour.checkAgainAskOwner',
  'cour.settings',
  'od.createRefusedTitle',
  'od.bookAgain',
  'od.bookAgainWait',
  'dash.createRefused',
  'dash.alert.COURIER_CREATE_NOT_PERMITTED',
];

test('the courier-permission state has words in English and Bangla', () => {
  for (const key of CREATE_KEYS) {
    for (const table of [en, bn]) {
      assert.ok(table[key] && table[key].trim().length > 0, `${key} has text`);
      assert.ok(!/CREATE_NOT_PERMITTED|COURIER_CREATE_REFUSED/.test(table[key]), `${key} shows no raw code`);
    }
  }
  assert.equal(en['od.createRefusedTitle'], 'Not booked — courier permission');
  assert.equal(bn['od.createRefusedTitle'], 'বুকিং হয়নি — কুরিয়ার অনুমতি');
});

test('helpers: courier settings for a refused booking, reason copy by language', async () => {
  const { accountReasonCopy, createNotPermitted, needsCourierSettings } = await import('../lib/couriers.ts');
  assert.equal(needsCourierSettings('COURIER_CREATE_REFUSED'), true);
  assert.equal(needsCourierSettings('INVALID_COURIER_CREDENTIALS'), true);
  assert.equal(needsCourierSettings('COURIER_CHECK_UNAVAILABLE'), false, 'retry later, nothing to fix');
  assert.equal(needsCourierSettings(null), false);
  const account = {
    status_reason: 'CREATE_NOT_PERMITTED',
    status_reason_message: 'Steadfast accepts your API key but refused…',
    status_reason_message_bn: 'আপনার API key Steadfast গ্রহণ করে…',
    panel_hint: 'In Steadfast: open the API page…',
    panel_hint_bn: 'Steadfast-এ: মার্চেন্ট প্যানেলের API পেজ…',
  };
  assert.equal(createNotPermitted(account), true);
  assert.equal(createNotPermitted({ status_reason: null }), false);
  assert.equal(createNotPermitted(undefined), false);
  assert.deepEqual(accountReasonCopy(account, 'bn'), { message: account.status_reason_message_bn, hint: account.panel_hint_bn });
  assert.deepEqual(accountReasonCopy({ ...account, panel_hint_bn: null }, 'bn').hint, account.panel_hint);
});

test('Couriers, Home and the order screen all show the courier-permission state', () => {
  const page = readFileSync(new URL('../app/(app)/(workstation)/couriers/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /data-testid="courier-create-refused-banner"/);
  assert.match(page, /data-testid="courier-create-refused-card"/);
  assert.match(page, /cour\.createRefusedBadge/);
  assert.match(page, /cour\.checkAgain'/);
  const home = readFileSync(new URL('../components/seller/desk/DayChecks.tsx', import.meta.url), 'utf8');
  assert.match(home, /createNotPermitted\(account\)/);
  assert.match(home, /dash\.createRefused/);
  const panel = readFileSync(new URL('../components/OrderPanel.tsx', import.meta.url), 'utf8');
  assert.match(panel, /booking_error_code === 'COURIER_CREATE_REFUSED'/);
  assert.match(panel, /disabled=\{!allowed\}/, 'Book again waits for Check again');
  assert.match(panel, /needsCourierSettings\(errorCode\)/, 'a refused booking offers Courier settings');
});
