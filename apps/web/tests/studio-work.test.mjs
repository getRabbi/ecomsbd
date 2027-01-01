/** Creator Studio final, S6: My work's five steps, the chat's short answers, the Settings groups. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { workNoticeHref } from '../lib/market-trust.ts';
import { ANSWERS, answersFor, dueDay, payHint, sortHires, WORK_STEPS, workAt, workNow, workTab } from '../lib/studio-work.ts';
import { studioWorkBn, studioWorkEn } from '../lib/studio-work-strings.ts';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const NOW = Date.parse('2027-01-10T06:00:00Z'); // noon in Dhaka
const DAY = 86_400_000;
const at = (ms) => new Date(NOW + ms).toISOString();
const hire = (state, more = {}) => ({ state, format: 'SHORT_VIDEO', protection: 'ESCROW', fund_by: null, respond_by: null, draft_due_at: at(2 * DAY), publish_by: null, ...more });

test('five steps: every state of a hire in the API stands somewhere or is no running job', () => {
  const states = read('../../../backend/app/hires/models.py').match(/class HireState[\s\S]*?\n\n\n/)[0];
  const all = [...states.matchAll(/^ {4}([A-Z_]+) = "/gm)].map((m) => m[1]);
  assert.ok(all.length >= 15, String(all.length));
  const none = all.filter((state) => workAt(state) === null).sort();
  assert.deepEqual(none, ['CANCELLED', 'DECLINED', 'EXPIRED', 'OFFERED']);
  for (const state of all) {
    const now = workNow(hire(state), NOW);
    for (const words of [studioWorkEn, studioWorkBn]) {
      assert.ok(words[`wk.l.${now.line}`], `${state} ${now.line}`);
      assert.ok(words[`wk.do.${now.act}`], `${state} ${now.act}`);
    }
  }
  assert.equal(WORK_STEPS.length, 5);
});

test('what is due and whose turn it is', () => {
  assert.deepEqual(workNow(hire('IN_PROGRESS'), NOW), { line: 'draft', due: at(2 * DAY), act: 'draft', mine: true });
  assert.equal(workNow(hire('IN_PROGRESS', { draft_due_at: at(-DAY) }), NOW).line, 'draftLate');
  assert.equal(workNow(hire('REVISION_REQUESTED'), NOW).act, 'draft');
  assert.deepEqual(workNow(hire('DRAFT_SUBMITTED', { review_due_at: at(DAY) }), NOW), { line: 'watching', due: at(DAY), act: 'seeDraft', mine: false });
  assert.equal(workNow(hire('DRAFT_APPROVED', { publish_due_at: at(DAY) }), NOW).line, 'post');
  assert.equal(workNow(hire('DRAFT_APPROVED', { publish_due_at: at(-DAY) }), NOW).line, 'postLate');
  assert.equal(workNow(hire('ACCEPTED', { fund_by: at(DAY) }), NOW).line, 'fund');
  assert.equal(workNow(hire('ACCEPTED', { protection: 'DIRECT', fund_by: at(DAY) }), NOW).line, 'start');
  assert.equal(workNow(hire('PUBLISHED'), NOW).mine, false);
  assert.equal(workNow(hire('PUBLISHED', { deliverable_state: 'FIX_NEEDED' }), NOW).act, 'fix');
});

test('a job for files hands over files: there is no post', () => {
  const files = hire('DRAFT_APPROVED', { format: 'UGC_ASSET' });
  assert.equal(workNow(files, NOW).act, 'files');
  assert.deepEqual(workNow({ ...files, deliverable_state: 'FILES_DELIVERED' }, NOW), { line: 'filesDone', due: null, act: 'open', mine: false });
});

test('an older server without the new dates still gives a line', () => {
  const now = workNow({ state: 'DRAFT_SUBMITTED', format: 'SHORT_VIDEO' }, NOW);
  assert.equal(now.due, null);
  // The sentence of a line without a day must not have a place for one.
  for (const line of ['change', 'watching', 'filesDone', 'fix', 'live', 'dispute', 'done', 'ended', 'start']) {
    for (const words of [studioWorkEn, studioWorkBn]) assert.doesNotMatch(words[`wk.l.${line}`], /\{date\}/, line);
  }
});

test('jobs: the creator\'s turn first, then by day; offers and ended ones apart', () => {
  const list = [
    { id: 'watch', ...hire('DRAFT_SUBMITTED') },
    { id: 'later', ...hire('IN_PROGRESS', { draft_due_at: at(5 * DAY) }) },
    { id: 'soon', ...hire('IN_PROGRESS', { draft_due_at: at(DAY) }) },
    { id: 'offer', ...hire('OFFERED') },
    { id: 'paid', ...hire('SETTLED') },
    { id: 'no', ...hire('DECLINED') },
  ];
  const { offers, running, ended } = sortHires(list, NOW);
  assert.deepEqual(running.map((item) => item.id), ['soon', 'later', 'watch']);
  assert.deepEqual(offers.map((item) => item.id), ['offer']);
  assert.deepEqual(ended.map((item) => item.id), ['paid', 'no']);
});

test('the money of a job says what it is', () => {
  assert.equal(payHint({ pricing_model: 'FLAT', protection: 'ESCROW' }), 'live');
  assert.equal(payHint({ pricing_model: 'CPV', protection: 'ESCROW' }), 'most');
  assert.equal(payHint({ pricing_model: 'COMMISSION', protection: 'COMMISSION_ONLY' }), 'order');
});

test('tabs: jobs only where paid jobs are open, the links otherwise', () => {
  assert.equal(workTab(null, true), 'hires');
  assert.equal(workTab(null, false), 'links');
  assert.equal(workTab('hires', false), 'links');
  assert.equal(workTab('offers', false), 'offers');
  assert.equal(workTab('what', true), 'hires');
});

test('a day is counted by the calendar in Dhaka', () => {
  const late = Date.parse('2027-01-10T17:00:00Z'); // 23:00 in Dhaka
  assert.equal(dueDay('2027-01-10T17:59:00Z', late), 'today');
  assert.equal(dueDay('2027-01-10T18:30:00Z', late), 'tomorrow');
  assert.equal(dueDay('2027-01-12T06:00:00Z', late), 'on');
  assert.equal(dueDay('2027-01-09T06:00:00Z', late), 'late');
});

test('short answers fit the state, and only fill the box', () => {
  assert.equal(answersFor(null, false), 'ask');
  assert.equal(answersFor(null, true), 'deal');
  assert.equal(answersFor('OFFERED', false), 'offer');
  assert.equal(answersFor('FUNDED', false), 'draft');
  assert.equal(answersFor('DRAFT_SUBMITTED', false), 'check');
  assert.equal(answersFor('SETTLED', false), null);
  assert.equal(answersFor('CANCELLED', false), null);
  for (const [set, count] of Object.entries(ANSWERS)) {
    for (const words of [studioWorkEn, studioWorkBn]) {
      for (let n = 1; n <= count; n += 1) assert.ok(words[`ms.q.${set}${n}`], `${set}${n}`);
      assert.equal(words[`ms.q.${set}${count + 1}`], undefined);
    }
  }
  assert.match(read('../components/market/DealInbox.tsx'), /<QuickAnswers thread=\{data\.thread\} onPick=\{setBody\} \/>/);
});

test('every word exists in both languages, with the same places to fill in', () => {
  const slots = (text) => [...new Set([...text.matchAll(/\{(\w+)(?:\|[^}]*)?\}/g)].map((m) => m[1]))].sort().join();
  assert.deepEqual(Object.keys(studioWorkBn).sort(), Object.keys(studioWorkEn).sort());
  for (const key of Object.keys(studioWorkEn)) assert.equal(slots(studioWorkBn[key]), slots(studioWorkEn[key]), key);
});

test('old addresses lead to the tab, and a notice opens its own', () => {
  assert.match(read('../app/(app)/(studio)/studio/deals/page.tsx'), /\/studio\/work\?tab=links\$\{reviews/);
  assert.match(read('../app/(app)/(studio)/studio/hires/page.tsx'), /\/studio\/work\?tab=/);
  assert.equal(workNoticeHref('INVITE_RECEIVED'), '/studio/work?tab=offers');
  assert.equal(workNoticeHref('APPLICATION_DECLINED'), '/studio/work?tab=applications');
  assert.equal(workNoticeHref('DEAL_ENDED'), null);
  assert.equal(workNoticeHref(undefined), null);
});

test('Settings: the switches are the topics of the API, in both languages', () => {
  const topics = [...read('../../../backend/app/notifications/topics.py').match(/class Topic[\s\S]*?\n\n\n/)[0].matchAll(/^ {4}([A-Z_]+) = "/gm)].map((m) => m[1]);
  const page = read('../components/studio/SettingsHome.tsx');
  assert.equal(topics.length, 6);
  for (const topic of topics) {
    assert.match(page, new RegExp(`'${topic}'`));
    assert.ok(studioWorkEn[`sg.t.${topic}`] && studioWorkBn[`sg.t.${topic}`], topic);
  }
  // While shops pay straight there is nothing to withdraw, so nothing about it is offered.
  assert.match(page, /escrow \|\| \(topic !== 'WITHDRAWAL' && topic !== 'WITHDRAW_AGAIN'\)/);
});

test('the shop has its own chat and never loads the Studio\'s', () => {
  assert.match(read('../app/(app)/(seller)/creators/inbox/page.tsx'), /<SellerMessages \/>/);
  assert.doesNotMatch(read('../components/seller/messages/SellerMessages.tsx'), /studio\/ChatHead|DealInbox|studio-work-register/);
});
