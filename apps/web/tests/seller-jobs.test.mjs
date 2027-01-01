import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { jobTitle } from '../lib/channel.ts';

import { sellerBn, sellerEn } from '../lib/seller-strings.ts';
import { askedFor, changeText, draftChoice, JOB_STEPS, jobNow, notesOf, playable, sortJobs } from '../lib/seller-jobs.ts';
import { knownAbout, productState, sellerTab, sortProducts } from '../lib/seller-work.ts';

/** Seller app final, S5: a shop's jobs, the draft it looks at, products and requests. */
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const NOW = Date.parse('2027-01-01T06:00:00Z');
const later = '2027-01-03T12:00:00Z';
const before = '2026-12-30T12:00:00Z';
const job = (state, more = {}) => ({ id: state, state, format: 'SHORT_VIDEO', protection: 'DIRECT_UNPROTECTED', draft_due_at: later, ...more });
const owed = (kind, state = 'DUE', due_at = later) => ({ kind, amount_paisa: 100_000, state, due_at });

test('D12: every state of a job is on one step with one thing to do', () => {
  const cases = [
    ['OFFERED', { respond_by: later }, 0, 'offer', 'open', false],
    ['ACCEPTED', { protection: 'ESCROW', fund_by: later }, 0, 'fund', 'fund', true],
    ['ACCEPTED', { owed: owed('ADVANCE') }, 0, 'advance', 'pay', true],
    ['ACCEPTED', { owed: owed('ADVANCE', 'MARKED') }, 0, 'advanceSent', 'message', false],
    ['ACCEPTED', {}, 1, 'start', 'message', false],
    ['FUNDED', {}, 1, 'draft', 'message', false],
    ['CONFIRMED', {}, 1, 'draft', 'message', false],
    ['IN_PROGRESS', { draft_due_at: before }, 1, 'draftLate', 'message', false],
    ['REVISION_REQUESTED', {}, 1, 'change', 'message', false],
    ['DRAFT_SUBMITTED', { review_due_at: later }, 2, 'review', 'watch', true],
    ['DRAFT_APPROVED', { publish_due_at: later }, 3, 'post', 'message', false],
    ['DRAFT_APPROVED', { publish_due_at: before }, 3, 'postLate', 'message', false],
    ['DRAFT_APPROVED', {}, 3, 'postSoon', 'message', false],
    ['DRAFT_APPROVED', { deliverable_state: 'FILES_DELIVERED' }, 3, 'filesIn', 'open', false],
    ['PUBLISHED', { deliverable_state: 'FIX_NEEDED' }, 3, 'fix', 'message', false],
    ['PUBLISHED', { seller_confirm_due_at: later }, 3, 'check', 'check', true],
    ['PUBLISHED', {}, 3, 'live', 'open', false],
    ['MEASURING', {}, 4, 'count', 'open', false],
    ['MEASURING', { settles_at: later }, 4, 'countTo', 'open', false],
    ['MEASURING', { settles_at: later, protection: 'ESCROW' }, 4, 'count', 'open', false],
    ['DISPUTED', {}, 4, 'dispute', 'open', false],
    ['SETTLED', { owed: owed('FINAL') }, 4, 'pay', 'pay', true],
    ['SETTLED', { owed: owed('FINAL', 'DUE', before) }, 4, 'payLate', 'pay', true],
    ['SETTLED', { owed: owed('FINAL', 'MARKED') }, 4, 'paySent', 'open', false],
    ['SETTLED', {}, 5, 'done', 'open', false],
    ['RESOLVED', {}, 5, 'done', 'open', false],
    ['DECLINED', {}, null, 'declined', 'open', false],
    ['EXPIRED', {}, null, 'expired', 'open', false],
    ['CANCELLED', {}, null, 'cancelled', 'open', false],
    // Called off after an approved draft: what is owed still stands on the list.
    ['CANCELLED', { owed: owed('FINAL') }, 4, 'pay', 'pay', true],
  ];
  for (const [state, more, at, line, act, mine] of cases) {
    const now = jobNow(job(state, more), NOW);
    assert.deepEqual([now.at, now.line, now.act, now.mine], [at, line, act, mine], `${state} ${JSON.stringify(more)}`);
    for (const key of [`s.job.line.${line}`, `s.job.do.${act}`]) assert.ok(sellerEn[key] && sellerBn[key], key);
    // A sentence with a day in it always has one.
    if (sellerEn[`s.job.line.${line}`].includes('{when}')) assert.ok(now.due, `${state} has its day`);
  }
  assert.equal(JOB_STEPS.length, 5);
});

test('the shop\'s turn comes first, then the nearest day; what is over stands apart', () => {
  const list = [job('SETTLED'), job('IN_PROGRESS'), job('DRAFT_SUBMITTED', { review_due_at: later }), job('CANCELLED', { id: 'owes', owed: owed('FINAL', 'DUE', before) }), job('DECLINED')];
  const { running, finished } = sortJobs(list, NOW);
  assert.deepEqual(running.map((one) => one.id), ['owes', 'DRAFT_SUBMITTED', 'IN_PROGRESS']);
  assert.deepEqual(finished.map((one) => one.id), ['SETTLED', 'DECLINED']);
});

test('D13: the checklist is the shop\'s own brief and blocks nothing', () => {
  const brief = { dos: ['Show the border'], donts: ['No other shop'], instructions: 'Film near a window' };
  const lines = askedFor(brief, { not: (what) => `Not in it: ${what}`, paid: 'Says it is paid' });
  assert.ok(lines.includes('Show the border') && lines.includes('Not in it: No other shop') && lines.at(-1) === 'Says it is paid');
  assert.deepEqual(askedFor(null, { not: (what) => what, paid: null }), []);
  const page = src('components/seller/work/ReviewDraft.tsx');
  assert.ok(!/disabled=\{[^}]*checked/.test(page), 'no button waits for the ticks');
});

test('approve, ask twice, then only turn down', () => {
  assert.equal(draftChoice({ state: 'IN_REVIEW', revisions_left: 2 }), 'change');
  assert.equal(draftChoice({ state: 'IN_REVIEW', revisions_left: 1 }), 'change');
  assert.equal(draftChoice({ state: 'IN_REVIEW', revisions_left: 0 }), 'refuse');
  assert.equal(draftChoice({ state: 'APPROVED', revisions_left: 2 }), null);
  const page = src('components/seller/work/ReviewDraft.tsx');
  for (const path of ['approve', 'request-revision', 'reject', 'notes']) assert.ok(page.includes(`\`\${path}/${path}\``), path);
});

test('notes stand in the order of the video and go along with the request', () => {
  const note = (id, at_seconds, more = {}) => ({ id, round: 1, at_seconds, body: id, side: 'SELLER', created_at: before, ...more });
  const notes = notesOf([note('end', null), note('late', 40), note('early', 5), note('old', 1, { round: 0 }), note('theirs', 6, { side: 'CREATOR' })], 1);
  assert.deepEqual(notes.map((one) => one.id), ['early', 'theirs', 'late', 'end']);
  assert.equal(changeText(notes, ' And louder ', (seconds) => `0:${String(seconds).padStart(2, '0')}`), '0:05 early\n0:40 late\nend\nAnd louder');
  assert.equal(changeText([note('x', null, { body: 'a'.repeat(1200) })], '', String).length, 1000);
});

test('a draft plays in the page only from a place we know', () => {
  assert.deepEqual(playable('https://www.youtube.com/shorts/abcdefghijk'), { kind: 'youtube', id: 'abcdefghijk' });
  assert.deepEqual(playable('https://youtu.be/abcdefghijk?t=3'), { kind: 'youtube', id: 'abcdefghijk' });
  assert.deepEqual(playable('https://www.tiktok.com/@x/video/7300000000000000000'), { kind: 'tiktok', id: '7300000000000000000' });
  assert.deepEqual(playable('https://files.example.com/draft.mp4'), { kind: 'file' });
  for (const no of [null, '', 'nonsense', 'http://youtu.be/abcdefghijk', 'javascript:alert(1)', 'https://drive.google.com/file/d/1/view', 'https://youtube.com.evil.example/watch?v=abcdefghijk']) assert.equal(playable(no), null, String(no));
});

test('products: a live one that runs out says so; ended ones stand last', () => {
  const item = (status, stock) => ({ status, results: stock === undefined ? undefined : { stock } });
  assert.deepEqual(
    [item('ACTIVE'), item('ACTIVE', null), item('ACTIVE', 6), item('ACTIVE', 5), item('ACTIVE', 0), item('PAUSED', 0), item('ENDED')].map(productState),
    ['on', 'on', 'on', 'low', 'out', 'paused', 'ended'],
  );
  assert.deepEqual(sortProducts([item('ENDED'), item('PAUSED'), item('ACTIVE')]).map((one) => one.status), ['ACTIVE', 'PAUSED', 'ENDED']);
});

test('D10: what is known about somebody who asks, measured only', () => {
  const say = { on: (p) => p, followers: (n) => `${n}f`, views: (n) => `${n}v`, arrive: (pct) => `${pct}%` };
  assert.deepEqual(knownAbout({ platform: 'youtube', followers: 96_000, median_views: 41_000, arrive_bps: 8_640, arrive_of: '10+' }, say), ['youtube', '96000f', '41000v', '86%']);
  assert.deepEqual(knownAbout({ platform: null, followers: 0, median_views: null, arrive_bps: null, arrive_of: null }, say), []);
});

test('D9: without paid jobs there is no Jobs and no Finished', () => {
  assert.equal(sellerTab('jobs', false), 'products');
  assert.equal(sellerTab('finished', false), 'products');
  assert.equal(sellerTab(null, true), 'jobs');
  assert.equal(sellerTab('requests', false), 'requests');
});

test("a job the shop gave no name has its format's name, in the reader's language", () => {
  const formats = readFileSync(new URL('../../../backend/app/hires/formats.yaml', import.meta.url), 'utf8');
  const named = [...formats.matchAll(/^ {4}name_en: "?(.*?)"?\r?$/gm)].map((match) => match[1]);
  assert.ok(named.length >= 14, String(named.length));
  for (const name of named) {
    assert.match(jobTitle(name, 'bn'), /[ঀ-৿]/, name);
    assert.doesNotMatch(jobTitle(name, 'en'), /\bhire\b/, name);
  }
  assert.equal(jobTitle('Reel / Short / TikTok', 'en'), 'Reel / Short / TikTok');
  assert.equal(jobTitle('Saree border video', 'bn'), 'Saree border video');
});
