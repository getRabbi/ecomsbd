import assert from 'node:assert/strict';
import test from 'node:test';

import {
  autoCallBn,
  autoCallEn,
  autoCallErrorKey,
  autoCallOffered,
  confirmationReasonKey,
  confirmationStateKey,
} from '../lib/auto-call.ts';

function info(overrides = {}, row = {}) {
  return {
    enabled: true,
    auto_call: true,
    confirmation: { id: 'c1', state: 'SELLER_REVIEW', reason_code: 'HIGH_RISK', next_action_at: null, ...row },
    ...overrides,
  };
}

test('every auto-call string has Bangla', () => {
  assert.deepEqual(Object.keys(autoCallBn).sort(), Object.keys(autoCallEn).sort());
  for (const [key, value] of Object.entries(autoCallBn)) {
    assert.ok(value.trim().length > 0, key);
  }
  assert.match(autoCallBn['ac.queuedQuiet'], /\{time\}/);
});

test('auto call is offered on a review row for order staff of a shop with calls', () => {
  assert.equal(autoCallOffered(info(), true), true);
  // Order viewers never see it (the API needs order.write).
  assert.equal(autoCallOffered(info(), false), false);
  // Never for a blocked customer.
  assert.equal(autoCallOffered(info({}, { reason_code: 'CUSTOMER_BLOCKED' }), true), false);
  // Only from review.
  for (const state of ['CALL_QUEUED', 'CALLING', 'SMS_LINK_SENT', 'CONFIRMED', 'CANCELLED']) {
    assert.equal(autoCallOffered(info({}, { state }), true), false, state);
  }
  // Not without the shop's automatic calls or the confirmation engine.
  assert.equal(autoCallOffered(info({ auto_call: false }), true), false);
  assert.equal(autoCallOffered(info({ enabled: false }), true), false);
  assert.equal(autoCallOffered({ enabled: true, auto_call: true, confirmation: null }, true), false);
  assert.equal(autoCallOffered(null, true), false);
});

test('refusals and labels map to known strings only', () => {
  for (const code of ['CONFIRMATION_CUSTOMER_BLOCKED', 'CONFIRMATION_CALL_LIMIT', 'NO_VOICE_CREDIT', 'AUTO_CALLS_OFF']) {
    const key = autoCallErrorKey(code);
    assert.ok(key && key in autoCallEn, code);
  }
  assert.equal(autoCallErrorKey('SOMETHING_ELSE'), null);
  assert.equal(autoCallErrorKey(undefined), null);
  assert.ok(confirmationStateKey('SELLER_REVIEW') in autoCallEn);
  assert.equal(confirmationStateKey('NEW_STATE'), null);
  assert.ok(confirmationReasonKey('HIGH_RISK') in autoCallEn);
  assert.equal(confirmationReasonKey(null), null);
});
