/** Studio final, S5: the payout method's form, Get verified and the Profile page. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { accountOf, EMPTY_PAY, mobileOf, payBody, payProblems, sameName } from '../lib/payout-form.ts';
import { VERIFY_HREF, VERIFY_ITEMS, verificationState } from '../lib/personas.ts';
import { channelRows, fromPaisa } from '../lib/profile-overview.ts';
import { scoreRows } from '../lib/setup-line.ts';
import { studioFinalBn, studioFinalEn } from '../lib/studio-final-strings.ts';
import { withdrawBn, withdrawEn } from '../lib/withdraw-strings.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const api = (file) => readFileSync(new URL(`../../../backend/app/${file}`, import.meta.url), 'utf8');

// ---------------------------------------------------------------- payout method

test('a mobile number is read however it is typed, and nothing else is one', () => {
  for (const text of ['01712345678', '+8801712345678', '88 01712-345678', ' 017 1234 5678 ', '০১৭১২৩৪৫৬৭৮']) assert.equal(mobileOf(text), '01712345678', text);
  for (const text of ['', '0171234567', '017123456789', '01212345678', 'abc', '8801712345']) assert.equal(mobileOf(text), null, text);
});

test('a bank account is 6 to 20 digits', () => {
  assert.equal(accountOf('1234-5678 901'), '12345678901');
  assert.equal(accountOf('১২৩৪৫৬'), '123456');
  for (const text of ['12345', '1'.repeat(21), '12A4567']) assert.equal(accountOf(text), null, text);
});

test('every kind says what is missing and sends only its own fields', () => {
  const phone = { ...EMPTY_PAY, kind: 'NAGAD', number: '+880 1812-345678', account_name: ' Sample Name ', bank_name: 'left over' };
  assert.deepEqual(payProblems({ ...EMPTY_PAY }), ['number', 'account_name']);
  assert.deepEqual(payProblems({ ...EMPTY_PAY, kind: 'BANK' }), ['bank_name', 'account_number', 'account_name']);
  assert.deepEqual(payProblems(phone), []);
  assert.deepEqual(payBody(phone), { kind: 'NAGAD', number: '01812345678', account_name: 'Sample Name' });
  const bank = { ...EMPTY_PAY, kind: 'BANK', bank_name: 'Sample Bank', account_number: '123 456 789', account_name: 'Sample Name', number: '01812345678' };
  assert.deepEqual(payBody(bank), { kind: 'BANK', bank_name: 'Sample Bank', branch: null, account_name: 'Sample Name', account_number: '123456789' });
  for (const field of ['number', 'account_name', 'bank_name', 'account_number']) assert.ok(withdrawEn[`pm.bad.${field}`] && withdrawBn[`pm.bad.${field}`], field);
});

test('two names of one person: capitals, spaces and dots do not count; a different one is only said', () => {
  assert.ok(sameName('Md. Sample Name', 'MD SAMPLE  NAME'));
  assert.ok(!sameName('Sample Name', 'Other Name'));
  assert.ok(!sameName('', ''));
  const page = src('components/studio/PayoutMethod.tsx');
  // The warning stands beside the button and never switches it off.
  assert.match(page, /disabled=\{busy\} data-testid="payout-save"/);
  assert.match(withdrawEn['pm.nameOther'], /You can save it/);
});

test('what is said about safety is true in both ways of paying', () => {
  const page = src('components/studio/PayoutMethod.tsx');
  // A shop that pays straight sees the number on its statement, whether others use a wallet or not.
  assert.match(page, /\n    \[LOCK, t\('pm\.safe\.shops'\), t\('pm\.safe\.shopsBody'\)\],/);
  assert.doesNotMatch(page, /pm\.safe\.only/);
  assert.match(page, /escrow \? \[CLOCK, t\('pm\.safe\.wait'\).*: \[CLOCK, t\('pm\.safe\.tell'\)/);
  assert.match(page, /moved \? \(escrow \? 'pm\.savedWait' : 'pm\.savedDue'\) : 'pm\.saved'/);
});

// ---------------------------------------------------------------- get verified

test('each item on the list leads to where it is done, and has its words', () => {
  assert.equal(VERIFY_ITEMS.CREATOR.length, 7);
  const right = {
    photo: '/studio/profile?edit=1', name: '/studio/profile?edit=1', handle: '/studio/profile?edit=1', niche: '/studio/profile?edit=1',
    city: '/studio/profile?edit=1', channel: '/studio/channels', receive_method: '/studio/settings?s=receive',
  };
  for (const item of VERIFY_ITEMS.CREATOR) {
    assert.equal(VERIFY_HREF[item], right[item], item);
    for (const words of [studioFinalEn, studioFinalBn]) assert.ok(words[`gv.${item}`] && words[`gv.todo.${item}`], item);
  }
});

test('sent only when complete; a reason from staff is shown; no time and no ID card', () => {
  const page = src('components/studio/GetVerified.tsx');
  assert.match(page, /disabled=\{left\.length > 0 \|\| busy\}.*data-testid="verification-submit"/);
  assert.match(page, /state === 'NEEDS_CHANGES' \? \([\s\S]*?data-testid="verification-reason"[\s\S]*?access\.verification\?\.reason \?\? access\.reason/);
  const access = (state) => ({ kind: 'CREATOR', approved: state === 'VERIFIED', status: state === 'VERIFIED' ? 'APPROVED' : 'PENDING', verification: { state, missing: [], reason: 'x' } });
  assert.equal(verificationState(access('NEEDS_CHANGES')), 'NEEDS_CHANGES');
  for (const words of [studioFinalEn, studioFinalBn]) {
    const all = Object.entries(words).filter(([key]) => key.startsWith('gv.')).map(([, text]) => text).join(' ');
    assert.ok(!/NID|ID card|passport|24 hours|২৪ ঘণ্টা|জাতীয় পরিচয়|এনআইডি/i.test(all));
  }
  assert.match(page, /me\?\.market_escrow \? \(\['withdraw'\] as const\) : \[\]/);
});

// ---------------------------------------------------------------- profile

/** The API's own steps, so a changed weight or a new step is seen here. */
const steps = [...api('network/service.py').split('SETUP_STEPS')[1].split('async def')[0].matchAll(/\("([a-z_]+)", (\d+), "([^"]+)"\)/g)].map((m) => ({ key: m[1], gain: Number(m[2]), href: m[3], done: false, locked: false, waiting: false }));

test('the score reaches 100, and what is left comes first', () => {
  assert.equal(steps.reduce((sum, step) => sum + step.gain, 0), 100);
  const some = steps.map((step) => ({ ...step, done: ['name', 'photo', 'bio', 'rate_card'].includes(step.key) }));
  const rows = scoreRows({ score: 40, steps: some });
  const firstDone = rows.findIndex((row) => row.done);
  assert.ok(rows.slice(0, firstDone).every((row) => !row.done) && rows.slice(firstDone).every((row) => row.done));
  // Name, photo and bio are one line once all three are there.
  assert.equal(rows[firstDone].key, 'about');
  assert.equal(rows[firstDone].gain, 30);
  assert.equal(rows.reduce((sum, row) => sum + row.gain, 0), 100);
  // One of them open: each has its own line again.
  const open = scoreRows({ score: 20, steps: some.map((step) => (step.key === 'bio' ? { ...step, done: false } : step)) });
  assert.ok(['bio', 'photo', 'name'].every((key) => open.some((row) => row.key === key)) && !open.some((row) => row.key === 'about'));
  assert.equal(scoreRows({ score: 0, steps }, true)[0].key, 'basics');
  for (const key of ['basics', 'about', ...steps.map((step) => step.key)]) for (const words of [studioFinalEn, studioFinalBn]) assert.ok(words[`pf.row.${key}`], key);
});

test('every step leads to a page that exists', () => {
  for (const step of steps) assert.ok(src(`app/(app)/(studio)${step.href.split(/[?#]/)[0]}/page.tsx`), step.href);
  const page = src('app/(app)/(studio)/studio/profile/page.tsx');
  assert.match(page, /<div id="intro">/);
  assert.match(page, /<div id="start">/);
  assert.match(page, /params\.get\('edit'\) !== null/);
});

test('one line per platform, the strongest proof first', () => {
  const status = (code, available) => ({ code, name: code, verified_views: true, needs_connection: true, available, blocked: null });
  const link = { id: 'l', platform: 'FACEBOOK_PAGE', url: 'https://www.facebook.com/sample', followers_declared: 900, followers_verified: null, verified: false };
  const channel = { id: 's', platform: 'youtube', url: 'u', handle: '@sample', title: null, followers: 50, verified_level: 'L1', status: 'PENDING', ownership_code: null, ownership_how_to: null };
  const tiktok = { id: 't', status: 'EXPIRED', sandbox: false, profile: { username: 'sample', display_name: null, followers: 7 } };
  const rows = channelRows([channel, { ...channel, id: 's2', status: 'VERIFIED' }], [tiktok], [link], [status('instagram', false)]);
  assert.deepEqual(rows.map((row) => [row.platform, row.state, row.name, row.followers]), [
    ['facebook', 'link', 'facebook.com/sample', 900],
    ['youtube', 'checked', '@sample', 50],
    ['tiktok', 'expired', '@sample', 7],
  ]);
  // Nothing anywhere: a platform that can be connected asks for it.
  assert.deepEqual(channelRows([], [], [], [status('youtube', true)]).map((row) => row.state), ['none', 'none', 'none', 'none']);
  // Nobody typed a count: no zero is shown as if it were one.
  assert.equal(channelRows([], [], [{ ...link, followers_declared: 0 }], [])[1].followers, null);
});

test('a package says its lowest price, or none', () => {
  assert.equal(fromPaisa({ model: 'FLAT', price_paisa: 500_000 }), 500_000);
  assert.equal(fromPaisa({ model: 'HYBRID', base_paisa: 100_000, commission_bps: 500 }), 100_000);
  assert.equal(fromPaisa({ model: 'CPV', rate_per_1000_paisa: 8_000 }), 8_000);
  assert.equal(fromPaisa({ model: 'COMMISSION', commission_bps: 500 }), null);
});
