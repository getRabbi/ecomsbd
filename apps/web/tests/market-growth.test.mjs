import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { confirmBn, confirmEn, shareDealUrl, shareTitle } from '../lib/confirm-link.ts';
import {
  REF_STORAGE_KEY,
  REFERRAL_STATES,
  boostActive,
  cleanRef,
  forgetRef,
  growthBn,
  growthEn,
  referralUrl,
  rememberRef,
  studioHref,
} from '../lib/market-growth.ts';

/**
 * V5 WP-M6.3 in the workstation: the referral code's trip from /earn through
 * sign-in to `POST /v1/creators`, the Studio card, smart replies in deal chat,
 * and the "share & earn" card on the customer's /c/ page.
 */

test('every growth string has English and Bangla, every referral state a label', () => {
  assert.deepEqual(Object.keys(growthBn).sort(), Object.keys(growthEn).sort());
  for (const [key, value] of Object.entries(growthBn)) {
    assert.ok(value.trim(), key);
  }
  for (const state of REFERRAL_STATES) {
    assert.ok(growthEn[`growth.ref.state.${state}`], state);
  }
  // The reward is visibility, never money.
  assert.doesNotMatch(growthEn['growth.ref.body'], /৳|taka|paisa/i);
});

test('a referral code is a handle: @ and case ignored, anything else dropped', () => {
  assert.equal(cleanRef('@Rima.Styles'), 'rima.styles');
  assert.equal(cleanRef('  nila_99 '), 'nila_99');
  for (const bad of [null, undefined, '', 'ab', 'a'.repeat(25), 'rima styles', '<script>', 'রিমা']) {
    assert.equal(cleanRef(bad), null, String(bad));
  }
  assert.equal(referralUrl('rima.styles'), 'https://ecomsbd.com/earn?ref=rima.styles');
  assert.equal(studioHref('https://app.ecomsbd.com', 'Rima'), 'https://app.ecomsbd.com/studio?ref=rima');
  assert.equal(studioHref('https://app.ecomsbd.com', 'x y'), 'https://app.ecomsbd.com/studio');
  assert.equal(studioHref('https://app.ecomsbd.com', null), 'https://app.ecomsbd.com/studio');
});

test('the code survives sign-in in local storage and is forgotten after sign-up', () => {
  const data = new Map();
  const store = {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  };
  assert.equal(rememberRef('?ref=Rima', store), 'rima');
  assert.equal(data.get(REF_STORAGE_KEY), 'rima');
  // Back from sign-in without the query: the stored code answers.
  assert.equal(rememberRef('', store), 'rima');
  // A bad code in the address does not replace a good one.
  assert.equal(rememberRef('?ref=%3Cx%3E', store), 'rima');
  forgetRef(store);
  assert.equal(rememberRef('', store), null);
  assert.equal(rememberRef('?ref=nila', null), 'nila');
});

test('the boost is on only before its end', () => {
  const now = new Date('2026-12-06T00:00:00Z');
  assert.equal(boostActive('2026-12-20T00:00:00Z', now), true);
  assert.equal(boostActive('2026-12-01T00:00:00Z', now), false);
  assert.equal(boostActive(null, now), false);
});

test('share & earn: public deal links and copy in both languages', () => {
  assert.deepEqual(Object.keys(confirmBn).sort(), Object.keys(confirmEn).sort());
  assert.equal(shareDealUrl('panjabi-x1', 'en'), 'https://ecomsbd.com/deals/panjabi-x1');
  assert.equal(shareDealUrl('panjabi-x1', 'bn'), 'https://ecomsbd.com/bn/deals/panjabi-x1');
  const deal = { slug: 's', title_en: 'Cotton Panjabi', title_bn: 'কটন পাঞ্জাবি', per_delivered_paisa: 12_000 };
  assert.equal(shareTitle(deal, 'bn'), 'কটন পাঞ্জাবি');
  assert.equal(shareTitle({ ...deal, title_bn: null }, 'bn'), 'Cotton Panjabi');
  assert.equal(shareTitle(deal, 'en'), 'Cotton Panjabi');
});

test('the screens wire it up', () => {
  const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
  // WP-S3: /earn is the site's creator page; the invite rides sign-up to the Studio.
  assert.match(read('../components/site/RolePages.tsx'), /creatorSignupHref\(locale, refCode\)/);
  assert.match(read('../lib/site-config.ts'), /signupHref\('creator', lang, studioHref\('', ref\)\)/);
  for (const page of ['../app/(network)/earn/page.site.tsx', '../app/(network)/bn/earn/page.site.tsx']) {
    assert.match(read(page), /refCode=/, page);
  }
  const studio = read('../app/(app)/(studio)/studio/page.tsx');
  assert.match(studio, /referrer_handle: ref/);
  assert.match(studio, /forgetRef\(/);
  assert.match(read('../app/(app)/(studio)/studio/level/page.tsx'), /<ReferralCard \/>/);
  assert.match(read('../components/market/ReferralCard.tsx'), /'\/market\/creator\/referrals'/);
  const inbox = read('../components/market/DealInbox.tsx');
  assert.match(inbox, /smart-replies/);
  assert.match(inbox, /data\?\.smart_replies/);
  // A suggestion fills the box; only the form's submit sends.
  assert.match(inbox, /onClick=\{\(\) => setBody\(reply\)\}/);
  const confirmPage = read('../app/c/[token]/page.tsx');
  assert.match(confirmPage, /view\?\.share/);
  // The customer's token never travels to the deal page as a referrer.
  assert.match(confirmPage, /rel="noopener noreferrer"/);
});
