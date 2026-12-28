import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { test } from 'node:test';

import { activeHref, NETWORK_NAV, STUDIO_NAV } from '../lib/nav.ts';
import { navPath } from '../lib/personas.ts';
import { parentOf, SECTION_TABS, sectionTabsOf } from '../lib/section-nav.ts';
import { currentStep, pipeline, stepOf, stepParam } from '../lib/studio-home.ts';

const root = new URL('../', import.meta.url);
const src = (file) => readFileSync(new URL(file, root), 'utf8');

/** Both dictionaries (EN and BN) have words for it. */
const words = readdirSync(new URL('lib/', root)).filter((name) => name.endsWith('.ts')).map((name) => src(`lib/${name}`)).join('\n');
const named = (key) => words.split(`'${key}': `).length === 3;

function pages(folder, at) {
  return readdirSync(new URL(folder, root)).flatMap((name) => {
    if (statSync(new URL(`${folder}/${name}`, root)).isDirectory()) return pages(`${folder}/${name}`, `${at}/${name}`);
    return name === 'page.tsx' ? [{ path: at, file: `${folder}/${name}` }] : [];
  });
}

test('Q-7: every Studio and Seller page is on the menu or says where it belongs', () => {
  const menu = new Set([...STUDIO_NAV, ...NETWORK_NAV].flatMap((group) => group.items.map((item) => item.href)));
  const all = [...pages('app/(app)/(studio)/studio', '/studio'), ...pages('app/(app)/(seller)/creators', '/creators')];
  assert.ok(all.length > 25, `found ${all.length} pages`);
  for (const { path, file } of all) {
    const text = src(file);
    const tabbed = text.includes('<DealTabs'); // Deals' own tabs lead back to Deals.
    assert.ok(menu.has(path) || parentOf(path) || tabbed || text.includes('redirect('), `${path}: no way back`);
  }
});

test('Q-7: a parent exists, and the menu highlights it or its own parent', () => {
  const menu = [...STUDIO_NAV, ...NETWORK_NAV].flatMap((group) => group.items.map((item) => item.href));
  for (const path of ['/studio/level', '/studio/channels', '/studio/rate-card', '/studio/disputes', '/studio/deals', '/studio/hires/1', '/studio/reviews', '/creators/hires/1']) {
    const parent = parentOf(path);
    assert.ok(parent, path);
    assert.equal(activeHref(navPath(path), menu), activeHref(navPath(parent.href), menu), path);
    assert.ok(named(parent.label), parent.label);
  }
  assert.equal(parentOf('/studio/level/').href, '/studio/profile');
  assert.equal(parentOf('/studio/deals/a-slug').href, '/studio/opportunities');
  for (const path of ['/studio', '/studio/profile', '/home', '/creators/deals', '/orders', '/dashboard']) assert.equal(parentOf(path), null, path);
});

test('Q-7: each tab of a Studio section is a page that shows those tabs', () => {
  for (const [section, tabs] of Object.entries(SECTION_TABS)) {
    for (const tab of tabs) {
      const file = `app/(app)/(studio)${tab.href}/page.tsx`;
      assert.ok(existsSync(new URL(file, root)), file);
      assert.ok(src(file).includes('<PageHeader'), file);
      assert.equal(sectionTabsOf(tab.href), section);
      assert.ok(named(tab.label), tab.label);
    }
  }
});

test('Q-7: the phone bar lights Home only on Home', () => {
  const menu = STUDIO_NAV.flatMap((group) => group.items.map((item) => item.href));
  assert.equal(activeHref(navPath('/studio/level'), menu), '/studio/profile');
  assert.equal(activeHref(navPath('/studio/inbox'), menu), '/studio/inbox');
  assert.equal(activeHref(navPath('/studio'), menu), '/studio');
  assert.match(src('components/shell.tsx'), /activeHref\(navPath\(pathname\), navFor\(app\)/);
});

test('Q-7: the money steps open on real money, never on a fixed step', () => {
  const now = new Date('2026-12-18T00:00:00Z');
  const at = (buckets) => pipeline({ buckets, open_clawbacks_paisa: 0, months: [], next_releases: [], settlement_mode: 'DIRECT' }, now);
  const some = { count: 2, amount_paisa: 500 };
  assert.equal(currentStep(at({})), null);
  assert.equal(currentStep(at({ tracked: some })), 'way');
  assert.equal(currentStep(at({ pending: some, on_hold: some })), 'hold');
  assert.equal(currentStep(at({ on_hold: some, due: some, paid: some })), 'due');
  assert.equal(currentStep(at({ paid: some })), 'paid');
  assert.equal(at({ tracked: some, pending: some })[0].count, 4);
  // Every commission state stands at a step, so "See these orders" never hides one.
  assert.deepEqual(['TRACKED', 'PENDING', 'EARNED', 'RELEASABLE', 'RELEASED', 'STATEMENTED', 'SETTLED', 'PAID_OUT'].map(stepOf), ['way', 'way', 'hold', 'due', 'due', 'due', 'paid', 'paid']);
  assert.equal(stepOf('VOID'), null);
  assert.equal(stepParam('hold'), 'hold');
  assert.equal(stepParam('x'), null);
  // Marketplace V2: the big sum is that step; each step opens its own orders.
  const block = src('components/market-v2/StudioHome.tsx');
  assert.match(block, /steps\.find\(\(step\) => step\.key === now\)/);
  assert.match(block, /\/studio\/earnings\?step=\$\{step\.key\}/);
});

test('Q-7: Seller Home asks for its picks at once and for the light Workstation figures', () => {
  const home = src('app/(app)/(seller)/home/page.tsx');
  // Marketplace V2: the matches come with Today, the creators with the matched feed.
  assert.match(home, /known && browse \? '\/market\/today' : null/);
  assert.match(home, /marketView \? feedPath\('home'\) : null/);
  assert.match(src('components/market-v2/SellerHome.tsx'), /'\/analytics\/today'/);
  assert.match(home, /me\?\.workstation_used === true && can\('money\.view'\) \? near\(<WorkstationToday \/>\)/);
});
