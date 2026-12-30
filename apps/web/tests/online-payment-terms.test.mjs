import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import { policySections } from '../app/privacy-policy/content.ts';
import { termsSections } from '../app/terms/content.ts';
import { ONLINE_PAYMENT_TEXT_REVIEWED, onlinePaymentPrivacy, onlinePaymentTerms, reviewed } from '../lib/online-payment-terms.ts';

const drafts = [onlinePaymentTerms, onlinePaymentPrivacy];

test('the text on paying online is on a page only after the legal review', () => {
  const pages = JSON.stringify([termsSections, policySections]);
  for (const draft of drafts) {
    for (const paragraph of [...draft.en, ...draft.bn]) {
      assert.equal(pages.includes(JSON.stringify(paragraph).slice(1, -1)), ONLINE_PAYMENT_TEXT_REVIEWED);
    }
  }
  assert.deepEqual(reviewed(['x'], false), []);
  assert.deepEqual(reviewed(['x'], true), ['x']);
});

test('the draft names the business, the one payment, the shared details and the refund rule', () => {
  for (const draft of drafts) assert.equal(draft.en.length, draft.bn.length);
  const terms = onlinePaymentTerms.en.join(' ');
  assert.match(terms, /MS Howlader Traders, the business that runs ecomsbd, collects the money/);
  assert.match(terms, /never charge you again by ourselves/);
  assert.match(terms, /return that payment in full/);
  assert.match(terms, /a pack is not refunded stays/);
  const privacy = onlinePaymentPrivacy.en.join(' ');
  for (const field of ['name', 'mobile number', 'e-mail address', 'address', 'city or upazila', 'district', 'post code', 'country', 'amount']) {
    assert.ok(privacy.includes(field), field);
  }
  // Nothing is promised that nobody confirmed: no licence, no support number, no day count.
  assert.doesNotMatch(`${terms} ${privacy}`, /licen[cs]e|hotline|\d+ (days|hours)|\+?880/i);
});

test('the ordinary pack rule and the review marks are still there', async () => {
  const price = termsSections.find((section) => section.id === 'price');
  assert.match(price.en.paragraphs.join(' '), /A pack is not refunded/);
  for (const file of ['../app/terms/content.ts', '../app/privacy-policy/content.ts', '../lib/online-payment-terms.ts']) {
    assert.match(await readFile(new URL(file, import.meta.url), 'utf8'), /LEGAL REVIEW REQUIRED/);
  }
});
