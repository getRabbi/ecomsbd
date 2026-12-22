import assert from 'node:assert/strict';
import test from 'node:test';

import {
  SWITCH_ORDER,
  blockerKey,
  canChange,
  capFor,
  parseWarningKey,
  shopSwitchesBn,
  shopSwitchesEn,
  withCap,
} from '../lib/shop-switches.ts';

test('every Features string has Bangla, and each switch has a title and a hint', () => {
  assert.deepEqual(Object.keys(shopSwitchesBn).sort(), Object.keys(shopSwitchesEn).sort());
  for (const [key, value] of Object.entries(shopSwitchesBn)) {
    assert.ok(value.trim().length > 0, key);
  }
  for (const key of SWITCH_ORDER) {
    assert.ok(shopSwitchesEn[`sw.${key}.title`], key);
    assert.ok(shopSwitchesEn[`sw.${key}.hint`], key);
  }
  assert.equal(shopSwitchesEn['sw.voice_calls.title'], 'Automatic confirmation call');
  assert.equal(shopSwitchesEn['sw.ai_parse.title'], 'AI order reading');
  assert.equal(shopSwitchesEn['sw.bdcourier.title'], 'Fraud check with my BD Courier key');
});

test('a switch can always be turned off, never here when read-only', () => {
  assert.equal(canChange({ available: false, enabled: false, read_only: false }), false);
  assert.equal(canChange({ available: false, enabled: true, read_only: false }), true);
  assert.equal(canChange({ available: true, enabled: false, read_only: false }), true);
  assert.equal(canChange({ available: true, enabled: true, read_only: true }), false);
});

test('blockers, caps and parse warnings read in words', () => {
  assert.equal(blockerKey(null), null);
  assert.equal(blockerKey('INTRO_NEEDED'), 'sw.b.INTRO_NEEDED');
  assert.equal(blockerKey('SOMETHING_NEW'), 'sw.b.NOT_AVAILABLE');
  const limits = {
    voice_calls_per_shop_per_day: 30,
    ai_readings_per_shop_per_month: 300,
    autopilot_orders_per_shop_per_day: 20,
  };
  assert.equal(capFor('voice_calls', limits), 30);
  assert.equal(capFor('ai_parse', limits), 300);
  assert.equal(capFor('autopilot', limits), 20);
  assert.equal(capFor('callback_sms', limits), null);
  assert.match(withCap(shopSwitchesEn['sw.voice_calls.hint'], 30), /At most 30 calls a day/);
  assert.match(withCap(shopSwitchesBn['sw.autopilot.hint'], 20, 'bn'), /২০টি/);
  assert.equal(parseWarningKey('AI_PARSE_LIMIT_REACHED'), 'sw.w.AI_PARSE_LIMIT_REACHED');
  assert.equal(parseWarningKey('ZONE_UNKNOWN'), null);
});
