import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { newSellerHref } from '../old-routes.mjs';

import {
  addDays, bidActions, briefOf, briefText, commissionOnly, draftTooEarly, emptyWizard, fromTemplate, HIRE_GROUPS, HIRE_STATES, hireActions, hireGroup,
  milestoneActions, myBidActions, stepProblems, timeLeft, workBn, workEn,
  firstAsked,
} from '../lib/hire-work.ts';
import { placementLine } from '../lib/placements.ts';

/** V6 WP-H2.5: campaigns, bids and hires on the web. */

const backend = (path) => readFileSync(new URL(`../../../backend/app/${path}`, import.meta.url), 'utf8');
const members = (source, name) => {
  const body = new RegExp(`class ${name}\\(StrEnum\\):([\\s\\S]*?)\\n\\n\\n`).exec(source)[1];
  return [...body.matchAll(/^ {4}([A-Z_]+) = "/gm)].map((m) => m[1]);
};

test('a shop that cannot hire yet hears it before the brief goes out', () => {
  const access = backend('hires/access.py');
  for (const problem of ['direct_off', 'seller_new', 'seller_overdue']) {
    assert.ok(access.includes(`return "${problem}"`), problem);
    assert.ok(workEn[`hire.w.problem.${problem}`] && workBn[`hire.w.problem.${problem}`], problem);
  }
  // 18:30 UTC on 14 March is already the 15th in Dhaka.
  const hiring = { problem: 'seller_new', hire_from: '2027-03-14T18:30:00Z' };
  assert.equal(draftTooEarly('2027-03-15', hiring), true);
  assert.equal(draftTooEarly('2027-03-16', hiring), false);
  assert.equal(draftTooEarly('2027-03-01', { problem: 'direct_off', hire_from: null }), false);
  assert.equal(draftTooEarly('2027-03-01', null), false);
  assert.equal(commissionOnly(['CPA']), true);
  for (const paid of [[], ['FLAT'], ['CPA', 'FLAT'], [undefined]]) assert.equal(commissionOnly(paid), false);
});

test('every string has English and Bangla', () => {
  assert.deepEqual(Object.keys(workBn).sort(), Object.keys(workEn).sort());
  for (const [key, value] of Object.entries(workBn)) assert.match(value, /[ঀ-৿]/, key);
});

test('states, reasons and labels mirror the API', () => {
  assert.deepEqual([...HIRE_STATES], members(backend('hires/models.py'), 'HireState'));
  for (const state of HIRE_STATES) assert.ok(workEn[`hire.w.hireState.${state}`], state);
  const campaigns = backend('hire_campaigns/models.py');
  for (const state of members(campaigns, 'HireCampaignState')) assert.ok(workEn[`hire.w.state.${state}`], state);
  for (const state of members(campaigns, 'BidState')) assert.ok(workEn[`hire.w.bidState.${state}`], state);
  const reasons = /REASONS = \(([\s\S]*?)\)/.exec(backend('hire_campaigns/eligibility.py'))[1];
  for (const [, reason] of reasons.matchAll(/"(\w+)"/g)) assert.ok(workEn[`hire.w.reason.${reason}`], reason);
  for (const state of HIRE_STATES) assert.ok(HIRE_GROUPS.includes(hireGroup(state)));
});

test('both sides read what the shop asked for, from either kind of hire', () => {
  const direct = { instructions: `${placementLine('MIDROLL_SEGMENT', 'END', 'en')}\nShow it in daylight\n\nSay the price`, references: ['https://youtu.be/x'] };
  assert.deepEqual(briefText(direct, true), {
    lines: ['Show it in daylight', 'Say the price'], dos: [], donts: [], references: ['https://youtu.be/x'],
  });
  const campaign = { key_messages: ['Soft cotton'], dos: ['Wear it'], donts: ['No price'], references: ['javascript:alert(1)'], samples_offered: false };
  assert.deepEqual(briefText(campaign), { lines: ['Soft cotton'], dos: ['Wear it'], donts: ['No price'], references: [] });
  assert.equal(briefText({ instructions: ' ', references: [] }), null);
  assert.equal(briefText(null), null);
});

test('the hire page: where to pay, what was sent, and what a refusal keeps', () => {
  // The shop: the creator's number, or in words that there is none yet.
  assert.match(readFileSync(new URL('../components/seller/work/JobPage.tsx', import.meta.url), 'utf8'), /\{hire\.pay_to \? <PayTo to=\{hire\.pay_to\}/);
  const page = readFileSync(new URL('../components/hire/HireDetail.tsx', import.meta.url), 'utf8');
  assert.match(page, /paidLine\(m\.trx_ref\)/); // the creator: how it was sent and the TrxID
  assert.match(page, /<BriefLines brief=\{brief\}/);
  const card = readFileSync(new URL('../components/hire/DeliverableCard.tsx', import.meta.url), 'utf8');
  assert.match(card, /if \(!saved\) return;\s+setUrl\(''\)/);
  const extras = readFileSync(new URL('../components/hire/HireExtras.tsx', import.meta.url), 'utf8');
  assert.match(extras, /protection === 'ESCROW' \? 'hire\.d\.disputeHint' : 'hire\.d\.disputeHintDirect'/);
});

test('the wizard builds the brief the API validates, in Dhaka time', () => {
  const today = '2027-03-01';
  const empty = emptyWizard(today);
  assert.deepEqual(stepProblems(empty, 0, today), ['title', 'category']);
  assert.deepEqual(stepProblems(empty, 2, today), ['format']);
  assert.deepEqual(stepProblems({ ...empty, format: 'UGC_ASSET' }, 2, today, false), []);
  assert.deepEqual(stepProblems({ ...empty, budget: '5000', perCreator: '9000' }, 3, today), ['perCreator']);
  assert.deepEqual(stepProblems(empty, 4, today), ['keyMessages']);
  const late = { ...empty, keyMessages: 'Soft cotton', applyUntil: addDays(today, 20) };
  assert.deepEqual(stepProblems(late, 4, today), ['timeline']);

  const template = {
    key: 'short-video-push', name_en: 'Many short videos', name_bn: 'অনেকগুলো শর্ট ভিডিও', objective: 'AWARENESS',
    formats: ['SHORT_VIDEO'], platforms: ['youtube', 'tiktok'], pricing_models: ['FLAT'],
    key_messages_en: ['Show the product in the first 3 seconds'], key_messages_bn: ['প্রথম ৩ সেকেন্ডে প্রোডাক্ট দেখান'],
  };
  const filled = {
    ...fromTemplate(empty, template, 'bn'),
    category: 'mens-fashion', budget: '50,000', perCreator: '5000', pricingMode: 'FIXED',
    fixedTerms: { model: 'FLAT', price_paisa: 300_000 },
  };
  for (const step of [0, 1, 2, 3, 4]) assert.deepEqual(stepProblems(filled, step, today), [], step);
  const brief = briefOf(filled);
  assert.equal(brief.title, 'অনেকগুলো শর্ট ভিডিও');
  assert.equal(brief.template_key, 'short-video-push');
  assert.deepEqual(brief.items, [{ format: 'SHORT_VIDEO', platforms: ['youtube'] }]);
  assert.equal(brief.budget_paisa, 5_000_000);
  assert.equal(brief.per_creator_max_paisa, 500_000);
  assert.deepEqual(brief.pricing_models, ['FLAT']);
  assert.deepEqual(brief.fixed_terms, { model: 'FLAT', price_paisa: 300_000, settle_days: 7 });
  assert.equal(brief.timeline.apply_until, '2027-03-08T23:59:00+06:00');
  assert.equal(brief.timeline.publish_from, '2027-03-16T00:00:00+06:00');
  assert.deepEqual(brief.key_messages, ['প্রথম ৩ সেকেন্ডে প্রোডাক্ট দেখান']);
});

test('each side gets the right buttons', () => {
  assert.deepEqual(bidActions({ state: 'SUBMITTED', kind: 'BID', agreed_at: null }), ['shortlist', 'counter', 'hire', 'decline']);
  assert.deepEqual(bidActions({ state: 'SHORTLISTED', kind: 'APPLICATION', agreed_at: 'x' }), ['hire', 'decline']);
  assert.deepEqual(bidActions({ state: 'COUNTERED', kind: 'BID', agreed_at: null }), ['counter', 'decline']);
  assert.deepEqual(bidActions({ state: 'ACCEPTED', kind: 'BID', agreed_at: null }), []);
  const counter = { terms: { model: 'FLAT' }, message: null, expires_at: 'x' };
  assert.deepEqual(myBidActions({ state: 'COUNTERED', can_edit: true, counter }, true), ['acceptCounter', 'declineCounter', 'withdraw']);
  assert.deepEqual(myBidActions({ state: 'SUBMITTED', can_edit: true, counter: null }, false), ['withdraw']);

  const hire = (state, side, protection = 'ESCROW') => hireActions({ state, side, protection });
  assert.deepEqual(hire('OFFERED', 'CREATOR'), ['accept', 'decline']);
  assert.deepEqual(hire('OFFERED', 'SELLER'), ['withdraw']);
  assert.deepEqual(hire('ACCEPTED', 'SELLER'), ['fund', 'cancel']);
  assert.deepEqual(hire('ACCEPTED', 'SELLER', 'DIRECT_UNPROTECTED'), ['cancel']);
  assert.deepEqual(hire('DRAFT_SUBMITTED', 'CREATOR'), []);
  assert.deepEqual(milestoneActions({ state: 'DUE', i_pay: true }), ['paid']);
  assert.deepEqual(milestoneActions({ state: 'MARKED', i_pay: false }), ['received', 'notReceived']);
  assert.deepEqual(milestoneActions({ state: 'MARKED', i_pay: true }), []);
});

test('countdowns', () => {
  const now = new Date('2027-03-01T00:00:00Z');
  assert.deepEqual(timeLeft('2027-03-01T05:30:00Z', now), { key: 'hire.w.leftHours', n: 6 });
  assert.deepEqual(timeLeft('2027-03-04T01:00:00Z', now), { key: 'hire.w.leftDays', n: 3 });
  assert.deepEqual(timeLeft('2027-02-28T00:00:00Z', now), { key: 'hire.w.over', n: 0 });
});

test('hire pages never live where the SMS campaigns do', () => {
  const app = new URL('../app/(app)/', import.meta.url);
  for (const page of [
    '(seller)/creators/work/page.tsx', '(seller)/creators/campaigns/new/page.tsx', '(seller)/creators/campaigns/[id]/page.tsx',
    '(seller)/creators/hires/[id]/page.tsx', '(seller)/creators/profile/page.tsx',
    '(studio)/studio/opportunities/page.tsx', '(studio)/studio/opportunities/[id]/page.tsx', '(studio)/studio/hires/page.tsx', '(studio)/studio/hires/[id]/page.tsx',
  ]) {
    assert.ok(existsSync(new URL(page, app)), page);
  }
  for (const page of ['(workstation)/campaigns/page.tsx', '(workstation)/campaigns/new/page.tsx', '(workstation)/campaigns/[id]/page.tsx']) {
    assert.doesNotMatch(readFileSync(new URL(page, app), 'utf8'), /\/hire\/|hire-work/, page);
  }
  // The public "Hire now" button opens the creator's page with the offer beside it.
  const views = readFileSync(new URL('../app/(network)/channel-views.tsx', import.meta.url), 'utf8');
  assert.match(views, /\/creators\/hire\?/);
  assert.equal(newSellerHref('/creators/hire?handle=rima&package=p1'), '/creators/profile?handle=rima&package=p1');
});

test('what a brief asks for is read from where the list of open campaigns has it', () => {
  const asked = { format: 'SHORT_VIDEO', platforms: ['youtube'] };
  const what = { format: 'SHORT_VIDEO', platform: 'youtube' };
  assert.deepEqual(firstAsked({ brief: { items: [asked] } }), what);
  assert.deepEqual(firstAsked({ brief: {}, items: [{ id: 'i', ...asked }] }), what);
  assert.equal(firstAsked({ brief: {} }), null);
});
