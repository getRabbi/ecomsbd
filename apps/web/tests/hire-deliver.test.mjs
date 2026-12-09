import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  API_PLATFORMS, clock, deliverActions, deliverBn, deliverEn, DELIVERABLE_STATES, DISCLOSURE_HELP, disclosureSteps,
  disputeKinds, FILE_FORMATS, parseClock,
  SCRIPT_STATES, stampProblems, TIMED_FORMATS,
} from '../lib/hire-deliver.ts';
import { moneyBn, moneyEn } from '../lib/market-money.ts';

/** V6 WP-H3.1: the draft and publish steps on the web. */

const backend = (path) => readFileSync(new URL(`../../../backend/app/${path}`, import.meta.url), 'utf8');
const members = (source, name) => {
  const body = new RegExp(`class ${name}\\(StrEnum\\):([\\s\\S]*?)\\n\\n\\n`).exec(source)[1];
  return [...body.matchAll(/^ {4}([A-Z_]+) = "/gm)].map((m) => m[1]);
};
/** `formats.yaml` as { code: { proofs, publishes } } (a tiny reader for this file only). */
const formats = () => {
  const out = {};
  for (const block of backend('hires/formats.yaml').split('\n  - code: ').slice(1)) {
    const code = block.split('\n')[0].trim();
    const proofs = /proofs: \[([^\]]*)\]/.exec(block)[1].split(',').map((p) => p.trim());
    out[code] = { proofs, publishes: !/publishes: false/.test(block) };
  }
  return out;
};

test('every string has English and Bangla', () => {
  assert.deepEqual(Object.keys(deliverBn).sort(), Object.keys(deliverEn).sort());
  for (const [key, value] of Object.entries(deliverBn)) assert.match(value, /[ঀ-৿]/, key);
});

test('states, formats, platforms and reasons mirror the API', () => {
  assert.deepEqual([...DELIVERABLE_STATES], members(backend('hires/models.py'), 'DeliverableState'));
  for (const state of DELIVERABLE_STATES) assert.ok(deliverEn[`hire.d.dState.${state}`], state);
  const catalogue = formats();
  const timed = Object.entries(catalogue)
    .filter(([, f]) => f.proofs.some((p) => p === 'TIMESTAMPS' || p === 'SEGMENT_TIMESTAMPS'))
    .map(([code]) => code);
  assert.deepEqual([...TIMED_FORMATS].sort(), timed.sort());
  assert.deepEqual([...FILE_FORMATS], Object.entries(catalogue).filter(([, f]) => !f.publishes).map(([c]) => c));
  const platforms = /API_PLATFORMS = \(([^)]*)\)/.exec(backend('hires/formats.py'))[1];
  assert.deepEqual([...API_PLATFORMS], [...platforms.matchAll(/"(\w+)"/g)].map((m) => m[1]));
  const service = backend('hires/deliverables.py');
  for (const key of Object.keys(deliverEn).filter((k) => k.startsWith('hire.d.reason.'))) {
    assert.ok(service.includes(`"${key.slice('hire.d.reason.'.length)}"`), key);
  }
});

test('every platform says how to show the paid-partnership label, with its own help page (§2.9)', () => {
  const all = /^PLATFORMS = \(\*API_PLATFORMS, ([^)]*)\)/m.exec(backend('hires/formats.py'))[1];
  const platforms = [...API_PLATFORMS, ...[...all.matchAll(/"(\w+)"/g)].map((m) => m[1])];
  for (const platform of platforms) {
    assert.ok(deliverEn[`hire.d.disclosureSteps.${disclosureSteps(platform)}`], platform);
    const help = DISCLOSURE_HELP[platform];
    if (platform === 'whatsapp') {
      assert.equal(help, undefined);
      assert.equal(disclosureSteps(platform), 'text');
      continue;
    }
    // an article about the label (its id or slug), never a help centre's front page
    assert.match(help, /^https:\/\/[^/]+\/(.+\/)?(\d{6,}|[a-z]+(-[a-z]+){3,})$/, platform);
  }
  assert.equal(disclosureSteps('facebook_group'), 'text');
  assert.equal(disclosureSteps('facebook_profile'), 'facebook');
  assert.equal(disclosureSteps(null), 'text');
});

test('timestamps follow the same rules as the API', () => {
  const midroll = { proofs: ['LIVE_LINK', 'SEGMENT_TIMESTAMPS'], min_on_screen_seconds: null, segment_seconds: [20, 90] };
  const lower = { proofs: ['TIMESTAMPS', 'SELLER_CONFIRM'], min_on_screen_seconds: 10, segment_seconds: null };
  const short = { proofs: ['LIVE_LINK'], min_on_screen_seconds: null, segment_seconds: [15, 90] };
  assert.deepEqual(stampProblems(midroll, []), ['timestamps_required']);
  assert.deepEqual(stampProblems(midroll, [{ start_s: 60, end_s: 120 }]), []);
  assert.deepEqual(stampProblems(midroll, [{ start_s: 60, end_s: 70 }]), ['segment_length']);
  assert.deepEqual(stampProblems(lower, [{ start_s: 5, end_s: 14 }]), ['on_screen_too_short']);
  assert.deepEqual(stampProblems(lower, [{ start_s: 5, end_s: 10 }, { start_s: 30, end_s: 35 }]), []);
  assert.deepEqual(stampProblems(short, []), []);
  assert.ok(stampProblems(lower, [{ start_s: 40, end_s: 20 }]).includes('timestamps_order'));
  assert.equal(parseClock('1:05'), 65);
  assert.equal(parseClock('1:02:03'), 3723);
  assert.equal(parseClock('90'), 90);
  assert.equal(parseClock(''), null);
  assert.equal(parseClock('1:x'), null);
  assert.equal(clock(65), '1:05');
});

test('each side gets its own buttons at each step', () => {
  const work = (state, more = {}) => ({
    state, revisions_left: 2, seller_confirm_due_at: null, seller_confirmed_at: null, late_cancel_from: null, ...more,
  });
  const creator = (state, format = 'SHORT_VIDEO') => ({ state, side: 'CREATOR', format });
  const seller = (state, format = 'SHORT_VIDEO') => ({ state, side: 'SELLER', format });
  assert.deepEqual(deliverActions(creator('FUNDED'), null), ['draft']);
  assert.deepEqual(deliverActions(creator('REVISION_REQUESTED'), work('CHANGES_REQUESTED')), ['draft']);
  assert.deepEqual(deliverActions(creator('DRAFT_SUBMITTED'), work('IN_REVIEW')), []);
  assert.deepEqual(deliverActions(creator('DRAFT_APPROVED'), work('APPROVED')), ['publish']);
  assert.deepEqual(deliverActions(creator('DRAFT_APPROVED', 'UGC_ASSET'), work('APPROVED')), ['files']);
  assert.deepEqual(deliverActions(creator('PUBLISHED'), work('FIX_NEEDED')), ['publish']);
  assert.deepEqual(deliverActions(creator('PUBLISHED'), work('PUBLISHED')), []);
  assert.deepEqual(deliverActions(seller('FUNDED'), null), []);
  assert.deepEqual(deliverActions(seller('DRAFT_SUBMITTED'), work('IN_REVIEW')), ['approve', 'revise']);
  // Every round used: approve, or reject and pay the kill fee (§2.6).
  assert.deepEqual(deliverActions(seller('DRAFT_SUBMITTED'), work('IN_REVIEW', { revisions_left: 0 })), ['approve', 'reject']);
  const due = { seller_confirm_due_at: '2027-01-01T00:00:00Z' };
  assert.deepEqual(deliverActions(seller('PUBLISHED'), work('PUBLISHED', due)), ['confirm']);
  assert.deepEqual(deliverActions(seller('MEASURING'), work('LIVE', { ...due, seller_confirmed_at: '2027-01-01T01:00:00Z' })), []);
  const now = new Date('2027-01-10T00:00:00Z');
  const late = work('APPROVED', { late_cancel_from: '2027-01-09T00:00:00Z' });
  assert.deepEqual(deliverActions(seller('DRAFT_APPROVED'), late, now), ['lateCancel']);
  const notYet = work('APPROVED', { late_cancel_from: '2027-01-11T00:00:00Z' });
  assert.deepEqual(deliverActions(seller('DRAFT_APPROVED'), notYet, now), []);
});

test('hire disputes: kinds labelled, each side may open what the API allows', () => {
  const models = backend('disputes/models.py');
  const kinds = /HIRE_DISPUTE_KINDS = frozenset\(\s*\{([\s\S]*?)\}/.exec(models)[1];
  for (const [, kind] of kinds.matchAll(/DisputeKind\.(\w+)/g)) {
    assert.ok(moneyEn[`dispute.kind.${kind}`] && moneyBn[`dispute.kind.${kind}`], kind);
  }
  const allowed = backend('hires/disputes.py');
  assert.match(allowed, /Party\.CREATOR: \{DisputeKind\.METRICS:/);
  assert.deepEqual(disputeKinds({ state: 'MEASURING', side: 'SELLER' }, false), ['DELIVERABLE_QUALITY', 'METRICS']);
  assert.deepEqual(disputeKinds({ state: 'PUBLISHED', side: 'SELLER' }, false), ['DELIVERABLE_QUALITY']);
  assert.deepEqual(disputeKinds({ state: 'MEASURING', side: 'CREATOR' }, false), ['METRICS']);
  assert.deepEqual(disputeKinds({ state: 'PUBLISHED', side: 'CREATOR' }, false), []);
  assert.deepEqual(disputeKinds({ state: 'MEASURING', side: 'SELLER' }, true), []);
  const scripted = /_SCRIPT_STATES = \(([\s\S]*?)\)/.exec(backend('../app/api/v1/hire_ai.py'))[1];
  assert.deepEqual([...SCRIPT_STATES], [...scripted.matchAll(/HireState\.(\w+)/g)].map((m) => m[1]));
});
