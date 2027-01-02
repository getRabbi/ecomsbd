import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { discoveryBn, discoveryEn } from '../lib/discovery.ts';
import { emptyAction, emptyWords } from '../lib/feed-empty.ts';
import { setupLine } from '../lib/setup-line.ts';
import { MATCH_HREF, nextStand, notShown, SHOWN_HREF, shownFirst, standing } from '../lib/standing.ts';
import { studioFinalBn, studioFinalEn } from '../lib/studio-final-strings.ts';
import { pipeline, splitDue } from '../lib/studio-home.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const step = (key, points, done = false) => ({ key, points, done, href: `/x/${key}`, locked: false, waiting: false });
const access = (over = {}) => ({
  status: 'APPROVED',
  setup: { score: 55, steps: [step('photo', 10), step('channel', 20, true), step('rate_card', 15)] },
  visibility: { shown: false, missing: ['photo'] },
  matching: { done: 1, total: 6, missing: ['photo', 'bio', 'niches', 'districts', 'posts'] },
  ...over,
});
const row = (rows, key) => rows.find((one) => one.key === key);

test('four answers, each with its own unit, never one number for another', () => {
  const rows = standing(access(), 'NICHES');
  assert.deepEqual(rows.map((one) => one.key), ['start', 'profile', 'shown', 'match']);
  assert.deepEqual([row(rows, 'start').n, row(rows, 'start').of], [2, 4]);
  assert.deepEqual([row(rows, 'profile').n, row(rows, 'profile').of], [55, 100]);
  assert.deepEqual([row(rows, 'match').n, row(rows, 'match').of], [1, 6]);
  assert.equal(row(rows, 'shown').done, false);
});

test('one next thing: the questions, then being found, then suggestions, then the rest', () => {
  assert.equal(nextStand(standing(access(), 'HANDLE')), 'start');
  assert.equal(nextStand(standing(access(), 'DONE')), 'shown');
  const found = access({ visibility: { shown: true, missing: [] } });
  assert.equal(nextStand(standing(found, 'DONE')), 'match');
  const known = { ...found, matching: { done: 6, total: 6, missing: [] } };
  assert.equal(nextStand(standing(known, 'DONE')), 'profile');
  assert.equal(nextStand(standing({ ...known, setup: { score: 100, steps: [step('photo', 10, true)] } }, 'DONE')), null);
});

test('a verified creator is told what still hides them, and our own check is no task of theirs', () => {
  const ticked = standing(access(), 'DONE');
  assert.equal(row(ticked, 'shown').href, SHOWN_HREF.photo);
  const waiting = standing(access({ status: 'REQUESTED', visibility: { shown: false, missing: ['blue_tick'] } }), 'DONE');
  assert.equal(row(waiting, 'shown').href, null);
  assert.notEqual(nextStand(waiting), 'shown');
  // A key this build does not know is left out, not shown raw.
  assert.deepEqual(notShown({ visibility: { shown: false, missing: ['later', 'channel'] } }), ['channel']);
  // An older API says nothing about it, so neither does the page.
  assert.equal(row(standing(access({ visibility: undefined, matching: undefined }), 'DONE'), 'shown'), undefined);
});

test("Home's line starts with what shops cannot find them without", () => {
  const setup = { score: 40, steps: [step('rate_card', 15), step('channel', 20), step('photo', 10)] };
  const first = shownFirst({ visibility: { shown: false, missing: ['photo', 'channel', 'public_page'] } });
  assert.deepEqual(first, ['photo', 'channel']);
  assert.equal(setupLine(setup, false, first).main.key, 'photo');
  assert.equal(setupLine(setup, true, first).main.key, 'basics');
});

test('an empty feed gives its reason and one way out, for every code the API sends', () => {
  const server = readFileSync(new URL('../../../backend/app/discovery/feed.py', import.meta.url), 'utf8');
  const codes = ['UNAVAILABLE', 'TAKEN', 'HIDDEN', 'OWN', 'LEVEL', 'AREA', 'FULL', 'NOT_FOLLOWING', 'NO_DEALS', 'SETUP', 'NO_MATCH'];
  const known = { ...discoveryEn, ...studioFinalEn };
  const bangla = { ...discoveryBn, ...studioFinalBn };
  for (const code of codes) {
    assert.ok(server.includes(`"${code}"`), code);
    for (const view of ['for_you', 'trending', 'new', 'following', 'search']) {
      const words = emptyWords(view, code);
      const go = emptyAction(view, code);
      for (const key of [words.title, words.hint, go.label]) {
        assert.ok(known[key], `${view} ${code} ${key}`);
        assert.ok(bangla[key], `${view} ${code} ${key} bn`);
      }
      assert.ok(go.view ? go.view !== view : go.href?.startsWith('/studio/'), `${view} ${code}`);
    }
  }
  assert.deepEqual(emptyWords('for_you', undefined), { title: 'disc.empty.for_you' });
});

test('the feed has no dead button: none under an empty feed, and a press reads on', () => {
  const feed = src('components/market/StudioFeed.tsx');
  assert.match(feed, /next && all\.length \?/);
  assert.match(feed, /while \(cursor\)/);
  assert.match(feed, /setFilters\(NO_DEAL_FILTERS\)/);
  assert.doesNotMatch(feed, /CompletenessCard/);
});

test('due is taken apart while shops pay straight, and adds up', () => {
  const earnings = {
    settlement_mode: 'DIRECT',
    eligible: { count: 2, amount_paisa: 30_000 },
    upcoming_releases: [],
    buckets: { estimated: { count: 1, amount_paisa: 5 }, on_hold: { count: 0, amount_paisa: 0 }, due: { count: 5, amount_paisa: 100_000 }, paid: { count: 0, amount_paisa: 0 } },
  };
  const due = { key: 'due', amount_paisa: 100_000, count: 5 };
  const { ready, listed } = splitDue(earnings, due);
  assert.equal(ready.amount_paisa + listed.amount_paisa, due.amount_paisa);
  assert.equal(ready.count + listed.count, due.count);
  assert.equal(splitDue({ ...earnings, settlement_mode: 'ESCROW' }, due).ready, null);
  assert.deepEqual(splitDue({ ...earnings, eligible: undefined }, due).listed, { amount_paisa: 100_000, count: 5 });
  assert.equal(typeof pipeline, 'function');
});

test('a missing payment has its own help, only while shops pay straight', () => {
  const page = src('app/(app)/(studio)/studio/earnings/page.tsx');
  assert.match(page, /money\.data && !escrow \? <PaymentHelp/);
  const help = src('components/studio/PaymentHelp.tsx');
  for (const go of ['/studio/inbox', 'onClaims', '/ecomsbd-support']) assert.ok(help.includes(go), go);
  // Every place a missing thing is fixed is a page of ours.
  for (const href of [...Object.values(SHOWN_HREF), ...Object.values(MATCH_HREF)]) assert.ok(href.startsWith('/'), href);
});
