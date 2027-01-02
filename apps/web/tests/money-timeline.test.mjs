import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { before, test } from 'node:test';

import { moneyTimeline, parseTimeline, timelineValues } from '../lib/money-timeline.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { bookAt, factsNow, priceFacts } from '../lib/site-price.ts';
import { workstationEn, workstationBn } from '../lib/workstation-strings.ts';
import { bundle, textOf } from './helpers/site-render.mjs';

/** Audit phase 2: a delivery is not a payment, and the days come from the live settings. */

const RULES = { hold_days: 12, statement_weekday: 1, statement_due_days: 5, confirm_days: null };
const at = (timeline, money = {}) => parseSiteConfig({ money: { timeline, ...money } });
const all = (timeline, locale, escrow) => {
  const { title, hint, steps } = moneyTimeline(timeline, locale, escrow);
  return [title, hint, ...steps.flatMap((step) => [step.title, step.line])].join('\n');
};

test('delivered, return time, owed, weekly list, paid, confirmed: in this order, in both languages', () => {
  for (const locale of ['en', 'bn']) {
    assert.deepEqual(moneyTimeline(RULES, locale).steps.map((step) => step.key), ['delivered', 'hold', 'eligible', 'list', 'paid', 'confirmed'], locale);
    assert.deepEqual(moneyTimeline(RULES, locale, true).steps.map((step) => step.key), ['delivered', 'hold', 'eligible', 'balance', 'withdraw'], locale);
  }
});

test('the days are the configured ones, and no number is said without them', () => {
  const en = all(RULES, 'en');
  for (const words of ['12 days', 'Every Tuesday', '5 days']) assert.ok(en.includes(words), words);
  assert.ok(all(RULES, 'bn').includes('১২ দিন') && all(RULES, 'bn').includes('মঙ্গলবার'));
  for (const locale of ['en', 'bn']) for (const escrow of [false, true]) assert.doesNotMatch(all(null, locale, escrow), /[0-9০-৯{}]|Friday|শুক্রবার/, locale);
  assert.deepEqual(Object.keys(timelineValues(null, 'en')).sort(), Object.keys(timelineValues(RULES, 'bn')).sort());
});

test('silence settles a payment only when the settings say so', () => {
  assert.doesNotMatch(all(RULES, 'en'), /without an answer/);
  assert.match(all({ ...RULES, confirm_days: 7 }, 'en'), /After 7 days without an answer/);
});

test('half a rule is no rule, and the live answer comes before the build', () => {
  for (const bad of [null, {}, { ...RULES, hold_days: '12' }, { ...RULES, statement_weekday: 7 }, { ...RULES, statement_due_days: -1 }]) assert.equal(parseTimeline(bad), null);
  assert.deepEqual(at(RULES).timeline, RULES);
  const build = priceFacts(at(RULES));
  assert.deepEqual(bookAt(build, 0).timeline, RULES);
  // An older API says nothing of it: the build's days stay.
  assert.deepEqual(factsNow(build, at(undefined)).timeline, RULES);
});

let box;
before(async () => {
  ({ box } = await bundle(`
    import { createElement as h } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { MoneyDays } from '@/components/site/HomeLive';
    import { PriceContext } from '@/components/site/prices';
    export const box = (locale, book) => renderToStaticMarkup(h(PriceContext.Provider, { value: { locale, book } }, h(MoneyDays)));
  `));
});

test('the homepage shows the steps with the live days', () => {
  const html = box('en', bookAt(priceFacts(at(RULES)), 0));
  assert.equal((html.match(/<li>/g) ?? []).length, 6);
  assert.ok(textOf(html).join(' ').includes('Every Tuesday'));
});

test('the paste box says what reads the text for this shop, and never that no AI is used', () => {
  for (const words of [workstationEn, workstationBn]) {
    assert.doesNotMatch(words['inbox.pasteHint'], /AI/);
    for (const key of ['pd.ai.on', 'pd.ai.off']) assert.match(words[key], /AI/);
  }
  const source = readFileSync(new URL('../components/PasteDetect.tsx', import.meta.url), 'utf8');
  assert.match(source, /useApi<\{ ai: boolean \}>\('\/orders\/parse\/reader'\)/);
  // No answer, no claim.
  assert.match(source, /reader\.data \? \(/);
});
