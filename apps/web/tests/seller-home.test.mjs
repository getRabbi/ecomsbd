import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { inDigits } from '../lib/digits.ts';
import { EXAMPLE_EARNS, NEEDS_SHOWN, accessFeature, mainStep, needHref, needWords, pageOf, running, SELLING_GO, sellingNow, sparkPath } from '../lib/seller-home.ts';
import { sellerBn, sellerEn } from '../lib/seller-strings.ts';
import { hideUntil, SAID, showSetup } from '../lib/setup-line.ts';
import { needsChange, nextStep, shopLine, shopRows, stepHref } from '../lib/shop-setup.ts';

/** WP-S5 Seller Home; seller final (S3); D3 (network-first): no Network | Business modes. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

const GAINS = { logo: 15, phone: 15, page_or_website: 15, name: 10, category: 10, about: 10, cover: 10, blue_tick: 10, city: 5 };
/** A shop page as the API answers it, with these steps done. */
function setup(done, extra = {}) {
  const five = ['logo', 'phone', 'page_or_website', 'name', 'category'].every((key) => done.includes(key));
  const { waiting = false, ...rest } = extra;
  const steps = Object.entries(GAINS).map(([key, gain]) => ({
    key,
    gain,
    done: done.includes(key),
    locked: key === 'blue_tick' && !done.includes(key) && (!five || waiting),
    waiting: key === 'blue_tick' && waiting,
  }));
  return { score: steps.reduce((sum, step) => sum + (step.done ? step.gain : 0), 0), steps, ...rest };
}
const ALL = Object.keys(GAINS);
const CHECKED = ['logo', 'phone', 'page_or_website', 'name', 'category'];
const home = (page, done = ['account']) => ({
  setup: page,
  start: { new_shop: true, invited: 0, invites_wanted: 3, steps: ['account', 'shop_page', 'product', 'invites'].map((key) => ({ key, done: done.includes(key) })) },
});

test('D6: nine steps make 100; the lines of the shop page show what is left first', () => {
  assert.equal(setup(ALL).score, 100);
  assert.equal(shopLine(setup(ALL)).kind, 'complete');
  assert.equal(nextStep(setup(ALL)), null);
  const half = setup(['phone', 'name', 'category', 'page_or_website', 'city']);
  assert.equal(half.score, 55);
  assert.deepEqual(shopRows(half).map((row) => [row.part, row.done]), [
    ['who', false], ['cover', false], ['about', false], ['tick', false], ['phone', true], ['page', true], ['city', true],
  ]);
  // One line for the logo, the name and the category: it says which of them is missing.
  assert.deepEqual(shopRows(half)[0].missing, ['logo']);
  assert.equal(nextStep(half).key, 'logo');
  assert.equal(stepHref('logo'), '/creators/shop-profile?edit=who');
  // The blue tick opens after the five things our team checks, and waits while they look.
  assert.equal(shopRows(half).find((row) => row.part === 'tick').locked, true);
  assert.equal(shopLine(setup([...ALL.filter((key) => key !== 'blue_tick')], { waiting: true })).kind, 'waiting');
});

test('a product that ended keeps its step, but a live one comes before the invitations', () => {
  const at = (selling, done = ['account', 'shop_page', 'product']) => ({ ...home(setup(ALL), done), selling: { live: 0, paused: 0, review: 0, drafts: 0, ...selling } });
  const said = (selling) => [sellingNow(at(selling)), mainStep(at(selling))];
  assert.deepEqual(said({ live: 1, paused: 2 }), ['live', 'invites']);
  assert.deepEqual(said({ paused: 1, drafts: 3 }), ['resume', 'product']);
  assert.deepEqual(said({ drafts: 1 }), ['draft', 'product']);
  assert.deepEqual(said({}), ['post', 'product']);
  // While our team looks at it the shop can only wait: no strong button.
  assert.deepEqual(said({ review: 1, drafts: 1 }), ['review', null]);
  // The shop page still comes first, and an older API changes nothing.
  assert.equal(mainStep(at({}, ['account'])), 'shop_page');
  assert.equal(mainStep(home(setup(ALL), ['account', 'shop_page', 'product'])), 'invites');
  // Every state has its words and its button in both languages.
  for (const [state, go] of Object.entries(SELLING_GO)) {
    for (const words of [sellerEn, sellerBn]) assert.ok(words[`s.ready.${state}`] && words[go.label], state);
  }
});

test('D6: the setup line stays away for 7 days, comes back, and at once when a change is asked', () => {
  const now = Date.parse('2026-12-30T10:00:00Z');
  const line = shopLine(setup(CHECKED));
  const hidden = hideUntil(now);
  assert.equal(showSetup(line, null, false, now), true);
  assert.equal(showSetup(line, hidden, false, now + 6.9 * 86_400_000), false);
  assert.equal(showSetup(line, hidden, false, now + 7 * 86_400_000), true);
  const declined = setup(CHECKED, { status: 'DECLINED', reason: 'The page does not open' });
  assert.equal(showSetup(shopLine(declined), hidden, needsChange(declined), now), true);
  // "Complete" is said once.
  assert.equal(showSetup(shopLine(setup(ALL)), null, false, now), true);
  assert.equal(showSetup(shopLine(setup(ALL)), SAID, false, now), false);
});

test('D4: a new shop has one strong button, on the first step it can do now', () => {
  assert.equal(mainStep(home(setup(['phone', 'name', 'category']))), 'shop_page');
  assert.equal(pageOf(home(setup(['phone', 'name', 'category']))), 'todo');
  // Everything our team checks is there: the step asks for the blue tick.
  const ask = home(setup(CHECKED), ['account', 'shop_page']);
  assert.deepEqual([pageOf(ask), mainStep(ask)], ['ask', 'shop_page']);
  // While our team looks, the shop can go on.
  const waits = home(setup(CHECKED, { waiting: true }), ['account', 'shop_page']);
  assert.deepEqual([pageOf(waits), mainStep(waits)], ['waiting', 'product']);
  assert.equal(pageOf(home(setup(CHECKED, { status: 'DECLINED' }), ['account', 'shop_page'])), 'change');
  const ready = home(setup([...CHECKED, 'blue_tick']), ['account', 'shop_page', 'product']);
  assert.deepEqual([pageOf(ready), mainStep(ready)], ['done', 'invites']);
  assert.equal(mainStep(home(setup(ALL), ['account', 'shop_page', 'product', 'invites'])), null);
  assert.equal(EXAMPLE_EARNS, 21_600);
});

/** The words as the app says them: `{n|one|many}` and Bangla digits. */
const sayIn = (locale) => {
  const words = locale === 'bn' ? sellerBn : sellerEn;
  const t = (key, vars = {}) => {
    assert.ok(words[key], `${locale} ${key}`);
    return words[key]
      .replace(/\{(\w+)\|([^|}]*)\|([^}]*)\}/g, (_, name, one, many) => (Number(vars[name]) === 1 ? one : many))
      .replace(/\{(\w+)\}/g, (_, name) => (typeof vars[name] === 'number' ? inDigits(String(vars[name]), locale) : String(vars[name] ?? `!${name}!`)));
  };
  return { t, locale, money: (p) => inDigits(`৳${p / 100}`, locale), short: (n) => inDigits(`${n / 1000}K`, locale), day: () => 'DAY', weekday: () => 'WEEKDAY', time: () => 'TIME' };
};
const need = (kind, extra = {}) => ({ kind, count: 1, title_en: null, title_bn: null, amount_paisa: null, due_at: null, days_late: null, name: null, handle: null, avatar_url: null, views: null, id: null, ...extra });
const KINDS = ['DRAFT', 'POST', 'PROBLEM', 'PAY', 'PAY_JOB', 'PAY_JOBS', 'BILL', 'CHECK', 'CALL', 'SEND', 'REQUEST', 'SAMPLE', 'BID', 'MESSAGE', 'REVIEW'];

test('D5: every need has words and an address, EN and BN, for one and for several', () => {
  for (const locale of ['en', 'bn']) {
    for (const kind of KINDS) {
      for (const count of [1, 3]) {
        const one = need(kind, { count, id: 'x1', name: 'Rima', title_en: 'Saree', title_bn: 'শাড়ি', amount_paisa: 45_600, due_at: '2027-01-02T12:00:00Z' });
        const words = needWords(one, sayIn(locale), Date.parse('2026-12-30T00:00:00Z'));
        for (const text of [words.title, words.action]) assert.ok(text && !/[!{}]|undefined|null/.test(text), `${locale} ${kind} ${count}: ${text}`);
        assert.doesNotMatch(words.detail, /[!{}]|undefined|null/, `${locale} ${kind}`);
        assert.match(needHref(one), /^\/(creators|inbox)/, kind);
        if (locale === 'bn') assert.doesNotMatch(words.title, /[0-9]/, `${kind}: Bangla digits`);
      }
    }
  }
});

test('D5: late money says how late; a deadline inside a day says the hour', () => {
  const en = sayIn('en');
  const now = Date.parse('2027-01-01T00:00:00Z');
  const late = needWords(need('PAY', { name: 'Samira', amount_paisa: 45_600, days_late: 6, due_at: '2026-12-26T00:00:00Z' }), en, now);
  assert.equal(late.late, true);
  assert.match(late.title, /Samira/);
  assert.match(late.title, /৳456/);
  assert.match(late.detail, /6 days/);
  assert.match(needWords(need('DRAFT', { due_at: '2027-01-01T20:00:00Z' }), en, now).detail, /TIME/);
  assert.match(needWords(need('DRAFT', { due_at: '2027-01-03T20:00:00Z' }), en, now).detail, /DAY/);
  // One payment opens that payment, several open the list.
  assert.equal(needHref(need('PAY', { id: 'p1' })), '/creators/money?pay=p1');
  assert.equal(needHref(need('PAY', { count: 3 })), '/creators/money');
  assert.equal(NEEDS_SHOWN, 5);
});

test('the sales line grows day by day; a day without sales stays flat', () => {
  assert.deepEqual(running([{ sales_paisa: 100 }, { sales_paisa: 0 }, { sales_paisa: 50 }]), [100, 100, 150]);
  assert.deepEqual(running([]), []);
  assert.equal(sparkPath([0, 0], 100, 50), 'M3.0 47.0 L97.0 47.0');
  assert.equal(sparkPath([5], 100, 50), 'M3.0 3.0');
  assert.equal(sparkPath([], 100, 50), '');
});

test('?access= takes only a seller feature the API accepts', () => {
  assert.equal(accessFeature('?access=commission'), 'commission');
  assert.equal(accessFeature('?access=views_youtube'), 'views_youtube');
  for (const search of ['', '?access=escrow', '?access=creator', '?access=../x']) assert.equal(accessFeature(search), null);
});

test('D3: no modes left in the web app (column and PATCH stay for old phone builds)', async () => {
  const { readdirSync, statSync, readFileSync } = await import('node:fs');
  const { join } = await import('node:path');
  const root = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
  const files = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.tsx?$/.test(name)) files.push(path);
    }
  };
  for (const dir of ['app', 'components', 'lib']) walk(join(root, dir));
  for (const file of files) {
    const text = readFileSync(file, 'utf8');
    for (const banned of ['/workspace/mode', "'NETWORK_SIMPLE'", 'ModeSwitch', 'BusinessSetup', 'setup=business', 'workspaceMode(']) {
      assert.ok(!text.includes(banned), `${file} still has ${banned}`);
    }
  }
});

test('Seller Home and the Workstation home are wired to the API, with no mode redirect', async () => {
  const home = await read('../app/(app)/(seller)/home/page.tsx');
  assert.match(home, /api\s*\.post\('\/early-access', \{ feature \}\)/);
  const dashboard = await read('../app/(app)/(workstation)/dashboard/page.tsx');
  assert.doesNotMatch(dashboard, /router\.replace\('\/home'\)/);
  const gate = await read('../components/ShopSetup.tsx');
  // R1: the chooser handles no role; the two shop questions only ever show to a seller.
  assert.match(gate, /if \(role === 'SELLER'\) return <ShopSetupPage shop=\{null\}/);
});

test('the first screen is one read; the lower cards wait and a phone never asks for them', async () => {
  const page = await read('../components/seller/home/SellerHome.tsx');
  const top = page.slice(page.indexOf('export function SellerHome'), page.indexOf('const ICONS'));
  // One read, and its last answer until that one is here.
  assert.deepEqual(top.match(/useApi<[^>]*>/g), ['useApi<SellerHomeAnswer>', 'useApi<SellerHomeAnswer | null>']);
  assert.match(page, /if \(phone\) return null;/);
  assert.equal((page.match(/<WhenNear /g) ?? []).length, 2);
  // D9: no price of a paid video while the shop cannot order one.
  assert.match(page, /hiring && creator\.prices\.SHORT_VIDEO/);
  // Nothing "waits for you" is said only when the shop page is done and a product is live.
  assert.match(page, /const step = needs\.length \|\| sell \? null : nextStep\(setup\);/);
});

test('the shop page shows the real public card and hides the reviews of a shop that has no market yet', async () => {
  const page = await read('../components/seller/shop/ShopPage.tsx');
  assert.match(page, /<ShopProfile shop=\{shop\.data\} preview card \/>/);
  assert.match(page, /can\('market\.view'\) && featureOpen\(me, 'deals'\) \? \(\s*<WhenNear/);
});
