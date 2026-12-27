import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { STUDIO_SECTIONS } from '../lib/market.ts';
import {
  BADGES,
  MAX_TAGS,
  REPLY_MAX,
  REPORT_REASONS,
  REVIEW_TAGS,
  SETTLED_REVIEWS,
  canSubmitReview,
  daysLeft,
  dealReviewHref,
  levelPercent,
  monthText,
  pendingJobs,
  ratingText,
  starLine,
  toggleTag,
  trustBn,
  trustEn,
} from '../lib/market-trust.ts';

/**
 * V5 WP-M6.1 in the workstation: the trust strings, review tags and form
 * rules, level progress, the level-up notice's link, the new pages.
 */

test('every trust string has English and Bangla, every tag and badge a label', () => {
  assert.deepEqual(Object.keys(trustBn).sort(), Object.keys(trustEn).sort());
  for (const [key, value] of Object.entries(trustBn)) {
    assert.ok(value.trim(), key);
  }
  for (const tag of [...REVIEW_TAGS.SELLER, ...REVIEW_TAGS.CREATOR]) {
    assert.ok(trustEn[`trust.tag.${tag}`], tag);
  }
  for (const badge of BADGES) {
    assert.ok(trustEn[`trust.badge.${badge}`] && trustEn[`trust.badge.how.${badge}`], badge);
  }
  for (const name of ['NEW', 'RISING', 'PRO', 'STAR']) {
    assert.match(trustBn[`trust.level.${name}`], /[ঀ-৿]/, name);
  }
});

test('the tags mirror the API: a side picks only its own, at most five', () => {
  // Mirrors backend/app/reviews/trust.py TAGS.
  const backend = readFileSync(new URL('../../../backend/app/reviews/trust.py', import.meta.url), 'utf8');
  for (const tag of [...REVIEW_TAGS.SELLER, ...REVIEW_TAGS.CREATOR]) {
    assert.ok(backend.includes(`"${tag}"`), tag);
  }
  assert.deepEqual(toggleTag('SELLER', [], 'PAYS_ON_TIME'), []);
  let picked = [];
  for (const tag of REVIEW_TAGS.SELLER) picked = toggleTag('SELLER', picked, tag);
  assert.equal(picked.length, MAX_TAGS);
  assert.deepEqual(toggleTag('SELLER', picked, picked[0]), picked.slice(1));
});

test('a review needs 1-5 stars and text within 500 characters', () => {
  assert.ok(!canSubmitReview(0, ''));
  assert.ok(canSubmitReview(1, '') && canSubmitReview(5, 'Great'));
  assert.ok(!canSubmitReview(6, ''));
  assert.ok(!canSubmitReview(4, 'x'.repeat(501)));
  assert.equal(starLine(4), '★★★★☆');
  assert.equal(starLine(0), '☆☆☆☆☆');
});

test('level progress and days left', () => {
  assert.equal(levelPercent({ delivered: 3, next: { min_delivered: 5 } }), 60);
  assert.equal(levelPercent({ delivered: 9, next: { min_delivered: 5 } }), 100);
  assert.equal(levelPercent({ delivered: 400, next: null }), 100);
  const now = new Date('2026-12-05T00:00:00Z');
  assert.equal(daysLeft('2026-12-06T12:00:00Z', now), 2);
  assert.equal(daysLeft('2026-12-04T00:00:00Z', now), 0);
  assert.equal(daysLeft(null, now), 0);
});

test('the level page is a Studio section and the level-up notice opens it', () => {
  assert.ok(STUDIO_SECTIONS.includes('level'));
  const routes = readFileSync(new URL('../lib/notifications.ts', import.meta.url), 'utf8');
  assert.match(routes, /market_studio_level: '\/studio\/level'/);
  for (const page of ['../app/(app)/(studio)/studio/reviews/page.tsx', '../app/(app)/(seller)/creators/reviews/page.tsx']) {
    const source = readFileSync(new URL(page, import.meta.url), 'utf8');
    assert.match(source, /PendingReviews/, page);
  }
  // The leaderboard never renders an amount.
  const views = readFileSync(new URL('../components/market/TrustViews.tsx', import.meta.url), 'utf8');
  assert.ok(!/formatPaisa|_paisa/.test(views));
});

const backend = (file) => readFileSync(new URL(`../../../backend/app/${file}`, import.meta.url), 'utf8');
const view = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

test('deals and hires waiting for a review are one list, the soonest to close first; an older API has deals only', () => {
  const deal = { contract_id: 'd', closes_at: '2026-12-20T00:00:00Z' };
  const hire = { hire_id: 'h', title: 'A video', closes_at: '2026-12-18T00:00:00Z' };
  assert.deepEqual(pendingJobs({ enabled: true, items: [deal], hire_items: [hire] }).map((job) => [job.kind, job.id]), [['HIRE', 'h'], ['DEAL', 'd']]);
  assert.deepEqual(pendingJobs({ enabled: true, items: [deal] }).map((job) => job.id), ['d']);
});

test('ratings and months are in the reader’s digits, always with one decimal', () => {
  assert.equal(ratingText('4.8', 'en'), '4.8');
  assert.equal(ratingText('5', 'en'), '5.0');
  assert.equal(ratingText('4.8', 'bn'), '৪.৮');
  assert.equal(monthText('2026-12', 'en'), 'Dec 2026');
  assert.match(monthText('2026-12', 'bn'), /২০২৬/);
});

test('the reply, report and "New" rules mirror the API', () => {
  assert.match(backend('reviews/trust.py'), new RegExp(`^REPLY_MAX = ${REPLY_MAX}$`, 'm'));
  assert.match(backend('reviews/trust.py'), new RegExp(`^PUBLIC_MIN_REVIEWS = ${SETTLED_REVIEWS}$`, 'm'));
  const reasons = /class ReportReason\(StrEnum\):([\s\S]*?)\n\n/.exec(backend('reviews/models.py'))[1];
  assert.deepEqual([...REPORT_REASONS], [...reasons.matchAll(/= "(\w+)"/g)].map((m) => m[1]));
  for (const reason of REPORT_REASONS) assert.ok(trustEn[`trust.report.${reason}`] && trustBn[`trust.report.${reason}`], reason);
});

test('stars are read out as words and big enough to tap; tags never show their code', () => {
  const source = view('components/market/TrustViews.tsx');
  assert.match(source, /minWidth: 44, minHeight: 44/);
  assert.ok(!source.includes('/5`'), 'no "4/5" labels');
  assert.match(view('app/(app)/(studio)/studio/brands/page.tsx'), /<ReviewsBlock key=/);
  // Marketplace V2: the creator's profile has its own block, with the same rules.
  assert.match(view('app/(app)/(seller)/creators/profile/page.tsx'), /<ReviewBlock key=/);
  const block = view('components/market-v2/ReviewBlock.tsx');
  assert.match(block, /role="img" aria-label=\{t\('mv\.stars'/);
  assert.ok(!block.includes('/5`') && !/>\{tag\}</.test(block));
});

test('a deal’s review notice opens that deal with its reviews; any other notice goes where it did', () => {
  const target = { contract_id: 'c1', event: 'REVIEW_OPEN' };
  assert.equal(dealReviewHref('/studio/deals', target), '/studio/deals?reviews=c1');
  assert.equal(dealReviewHref('/studio/deals', { ...target, event: 'ENDED' }), null);
  assert.equal(dealReviewHref('/studio/deals', { event: 'REVIEW_OPEN' }), null);
  assert.equal(dealReviewHref(undefined, target), null);
  assert.match(view('lib/notifications.ts'), /if \(review\) return review;/);
});
