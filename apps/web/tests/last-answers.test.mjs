import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { beforeEach, mock, test } from 'node:test';

import * as last from '../lib/last-answers.ts';

/** Q-10: a screen you come back to opens with what it showed last time. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const Q = '/orders|{}';
const keep = (question, data) => last.remember(question, data, last.currentEra());

beforeEach(() => {
  last.answersBelongTo('someone');
  last.forgetAnswers();
});

test('the last answer comes back, to exactly the same question only', () => {
  const orders = { items: [1] };
  keep(Q, orders);
  assert.equal(last.recall(Q), orders);
  assert.equal(last.recall('/orders|{"status":"CONFIRMED"}'), null);
  last.forgetAnswer(Q);
  assert.equal(last.recall(Q), null);
});

test('an old answer is not shown again, and only so many are kept', () => {
  mock.timers.enable({ apis: ['Date'] });
  keep(Q, 1);
  mock.timers.tick(last.KEEP_MS);
  assert.equal(last.recall(Q), 1);
  mock.timers.tick(1);
  assert.equal(last.recall(Q), null);
  mock.timers.reset();

  for (let i = 0; i <= last.MAX_KEPT; i += 1) keep(`q${i}`, i);
  assert.equal(last.recall('q0'), null);
  assert.equal(last.recall('q1'), 1);
  assert.equal(last.recall(`q${last.MAX_KEPT}`), last.MAX_KEPT);
});

test('nothing survives a write, a shop switch, a sign-out or another person', () => {
  keep(Q, 1);
  last.forgetAnswers();
  assert.equal(last.recall(Q), null);

  keep(Q, 2);
  last.answersBelongTo('someone'); // a token refresh: the same person
  assert.equal(last.recall(Q), 2);
  last.answersBelongTo('someone else');
  assert.equal(last.recall(Q), null);
  keep(Q, 3);
  last.answersBelongTo(null);
  assert.equal(last.recall(Q), null);
});

test('an answer asked for before the write or the switch is not kept when it lands after', () => {
  const asked = last.currentEra();
  last.forgetAnswers();
  last.remember(Q, 'the old shop', asked);
  assert.equal(last.recall(Q), null);
});

test('lists and figures only: never what a form starts from, a conversation or one record', () => {
  for (const path of ['/orders', '/market/money/summary', '/creators/explore?q=a', '/market/seller/analytics?days=7']) {
    assert.ok(last.isScreen(path), path);
  }
  for (const path of [
    '/me', '/tenant', '/team', '/products', '/customers', '/market/settings', '/market/creator/profile', '/couriers/accounts',
    '/market/creator/receive-method', '/shop/sms-settings', '/shop/delivery-rules', '/rate-card', '/hire-settings', '/discovery/preferences',
    '/orders/1', '/market/listings/1', '/market/threads/1/messages', '/market/statements/1', '/hires/1',
  ]) {
    assert.ok(!last.isScreen(path), path);
  }
});

test('wired in: the write path, uploads, another tab, the session; forms never ask for an old answer', () => {
  const api = read('lib/api.ts');
  assert.match(api, /if \(changes\) forgetAnswers\(\);\n  const send/);
  assert.match(api, /release\(\);\n    if \(changes\) forgetAnswers\(\);/);
  assert.match(api, /\.finally\(forgetAnswers\)/);
  assert.match(api, /export function forgetBootstrap\(\): void \{\n  hub\.forget\(\);\n  forgetAnswers\(\);/);
  assert.equal(read('lib/session.tsx').match(/answersBelongTo\(/g).length, 2);
  for (const form of [
    'components/AppSettings.tsx', 'components/listings/ListingWizard.tsx', 'app/(app)/(seller)/creators/settings/page.tsx',
    'app/(app)/(seller)/creators/shop-profile/page.tsx', 'app/(app)/(studio)/studio/profile/page.tsx', 'app/(app)/(workstation)/couriers/page.tsx',
  ]) {
    assert.ok(!/SHOWN|lastAnswer/.test(read(form)), form);
  }
  for (const file of ['lib/last-answers.ts', 'lib/useApi.ts']) assert.ok(!/localStorage|sessionStorage|indexedDB/.test(read(file)), file);
});
