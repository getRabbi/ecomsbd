import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { beforeEach, mock, test } from 'node:test';

import { homeReads } from '../lib/get-hub.ts';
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

test('what the API kept of a Home comes to exactly the questions asked, and only while the page opens', async () => {
  const [home, feed] = [last.questionOf('/market/seller-home'), last.questionOf('/discovery/feed', { surface: 'for_you' })];
  assert.equal(home, '/market/seller-home|{}');
  mock.timers.enable({ apis: ['Date'] });
  last.expectAnswers([home, feed], Promise.resolve({ [home]: { sales: 3 } }));
  assert.deepEqual(await last.comingAnswer(home), { sales: 3 });
  assert.equal(await last.comingAnswer(feed), null, 'the API had none');
  assert.equal(last.comingAnswer('/orders|{}'), null, 'never asked');
  mock.timers.tick(last.COMING_MS + 1);
  assert.equal(last.comingAnswer(home), null);
  mock.timers.reset();

  last.expectAnswers([home], Promise.reject(new Error('down')));
  assert.equal(await last.comingAnswer(home), null, 'a failed call costs nothing');
  last.expectAnswers([home], Promise.resolve({ [home]: 1 }));
  last.forgetAnswers();
  assert.equal(last.comingAnswer(home), null, 'a write, a shop switch or another person');
});

test('every read a Home names is one its screen makes, and one the API keeps', () => {
  const api = read('../../backend/app/common/last_answers.py');
  const studio = ['app/(app)/(studio)/studio/page.tsx', 'components/market-v2/StudioHome.tsx', 'components/studio/HomeOffers.tsx', 'components/studio/ProfileOverview.tsx', 'components/network/Access.tsx']
    .map(read).join('');
  const screens = { '/home': read('components/seller/home/SellerHome.tsx'), '/studio': studio };
  for (const [page, text] of Object.entries(screens)) {
    const reads = homeReads(page);
    assert.ok(reads.length > 0 && reads.length <= 12, page);
    for (const [path] of reads) {
      assert.ok(text.includes(`'${path}'`), `${page}: ${path}`);
      assert.ok(api.includes(`"/v1${path}"`), `kept: ${path}`);
      assert.ok(path === '/market/creator/profile' || last.isScreen(path), `shown: ${path}`);
    }
  }
  assert.deepEqual(homeReads('/orders'), []);
});

test('an old Home is on screen only until the answer, never in place of an error, never under the logo', () => {
  const hook = read('lib/useApi.ts');
  assert.match(hook, /if \(keeps && answered\.current === null\) \{\n\s+void comingAnswer\(question\)/);
  assert.match(hook, /settledTicket\.current !== ticket && !controller\.signal\.aborted/);
  assert.match(hook, /old = true;\n\s+release\(\);/);
  assert.match(hook, /if \(old\) setData\(null\);\n\s+setError\(caught\)/);
  assert.match(read('lib/boot.ts'), /const mine = kind === null \|\| studio === \(kind === 'CREATOR'\)/);
});

test('wired in: the write path, uploads, another tab, the session; forms never ask for an old answer', () => {
  const api = read('lib/api.ts');
  assert.match(api, /if \(changes\) forgetAnswers\(\);\n  const send/);
  assert.match(api, /release\(\);\n    if \(changes\) forgetAnswers\(\);/);
  assert.match(api, /\.finally\(forgetAnswers\)/);
  assert.match(api, /export function forgetBootstrap\(\): void \{\n  hub\.forget\(\);\n  forgetAnswers\(\);/);
  assert.equal(read('lib/session.tsx').match(/answersBelongTo\(/g).length, 2);
  for (const form of [
    'components/AppSettings.tsx', 'components/listings/ListingWizard.tsx', 'components/seller/settings/SellerSettings.tsx',
    'components/seller/shop/EditPart.tsx', 'app/(app)/(studio)/studio/profile/page.tsx', 'app/(app)/(workstation)/couriers/page.tsx',
  ]) {
    assert.ok(!/SHOWN|lastAnswer/.test(read(form)), form);
  }
  for (const file of ['lib/last-answers.ts', 'lib/useApi.ts']) assert.ok(!/localStorage|sessionStorage|indexedDB/.test(read(file)), file);
});
