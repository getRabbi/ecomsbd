import assert from 'node:assert/strict';
import test from 'node:test';

import {
  MAX_SCREENSHOT_BYTES,
  feedbackBn,
  feedbackEn,
  feedbackForm,
  feedbackProblem,
  feedbackScreen,
  webAppVersion,
} from '../lib/feedback.ts';

test('every feedback string has Bangla', () => {
  assert.deepEqual(Object.keys(feedbackBn).sort(), Object.keys(feedbackEn).sort());
  for (const [key, value] of Object.entries(feedbackBn)) assert.ok(value.trim().length > 0, key);
  assert.equal(feedbackBn['nav.feedback'], 'ফিডব্যাক পাঠান');
});

test('the screen is our own path only', () => {
  assert.equal(feedbackScreen('/orders/123?tab=1'), '/orders/123');
  assert.equal(feedbackScreen('https://evil.test/x'), null);
  assert.equal(feedbackScreen(null), null);
  assert.equal(feedbackScreen('/<script>'), null);
});

test('the form checks the text and the screenshot before sending', () => {
  assert.equal(feedbackProblem(' hi ', null), 'TOO_SHORT');
  assert.equal(feedbackProblem('x'.repeat(2001), null), 'TOO_LONG');
  assert.equal(feedbackProblem('Courier page slow', { type: 'image/gif', size: 10 }), 'NOT_AN_IMAGE');
  assert.equal(
    feedbackProblem('Courier page slow', { type: 'image/png', size: MAX_SCREENSHOT_BYTES + 1 }),
    'TOO_LARGE',
  );
  assert.equal(feedbackProblem('Courier page slow', { type: 'image/jpeg', size: 1000 }), null);
  const form = feedbackForm('  Courier page slow ', '/couriers', null, webAppVersion('2.3.1'));
  assert.equal(form.get('text'), 'Courier page slow');
  assert.equal(form.get('platform'), 'web');
  assert.equal(form.get('screen'), '/couriers');
  assert.equal(form.get('app_version'), 'web-2.3.1');
});
