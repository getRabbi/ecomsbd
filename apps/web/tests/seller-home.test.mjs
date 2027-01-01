import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import {
  accessFeature,
  creatorResults,
  hasResults,
  setupSteps,
} from '../lib/seller-home.ts';

/** WP-S5 Seller Home; D3 (network-first): no Network | Business modes. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const hrefs = (groups) => groups.flatMap((group) => group.items.map((item) => item.href));

test('the checklist: courier, first deal, first creator; deals are early access while off', () => {
  const none = { couriers: 0, market: true, listings: 0, contracts: 0, hires: 0 };
  assert.deepEqual(
    setupSteps(none).map((step) => step.state),
    ['todo', 'todo', 'todo'],
  );
  assert.deepEqual(
    setupSteps({ ...none, couriers: 1, listings: 2, hires: 1 }).map((step) => step.state),
    ['done', 'done', 'done'],
  );
  assert.deepEqual(
    setupSteps({ ...none, couriers: 1, market: false }).map((step) => step.state),
    ['done', 'early', 'early'],
  );
});

test('creator results count who works with the shop and what it owes', () => {
  const statements = {
    OPEN: { count: 1, amount_paisa: 10_000 },
    OVERDUE: { count: 1, amount_paisa: 2_500 },
    SETTLED: { count: 2, amount_paisa: 40_000 },
    PAID_MARKED: { count: 1, amount_paisa: 5_000 },
  };
  const results = creatorResults(statements, 2, 1);
  assert.deepEqual(results, { creators: 2, payablePaisa: 12_500, paidPaisa: 45_000, hires: 1 });
  assert.equal(hasResults(results), true);
  assert.equal(hasResults(creatorResults(undefined, 0, 0)), false);
});

test('?access= takes only a seller feature the API accepts', () => {
  assert.equal(accessFeature('?access=commission'), 'commission');
  assert.equal(accessFeature('?access=views_youtube'), 'views_youtube');
  for (const search of ['', '?access=escrow', '?access=creator', '?access=../x']) assert.equal(accessFeature(search), null);
});

const shop = (extra = {}) => ({ id: 'a', name: 'A', role: 'OWNER', onboarding_complete: true, kind: 'SELLER', ...extra });
const me = (extra = {}) => ({ user_id: 'u', tenants: [], permissions: [], ...extra });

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

test('Q-8: the first screen reads first and little, the cards below when they are near', async () => {
  const home = await read('../app/(app)/(seller)/home/page.tsx');
  const page = home.slice(home.indexOf('export default'), home.indexOf('function SetupSteps'));
  // The page itself reads its counts and Today (D13: one request more); the money and the
  // listings wait for a lower card, the overview too.
  assert.deepEqual(page.match(/useApi<[^;]*?'(\/[^']+)'/g)?.map((call) => call.match(/'(\/[^']+)'/)[1]), [
    '/market/seller/counts',
    '/market/today',
    '/market/reviews/count',
    '/market/money/summary',
    '/market/listings',
  ]);
  assert.match(page, /marketView && \(lower \|\| composing\) \? '\/market\/listings'/);
  assert.match(page, /marketView && lower && can\('money\.view'\) \? '\/market\/money\/summary'/);
  assert.match(page, /useOverview\(marketView && lower\)/);
  // The reviews to write are asked for only once the counts name a deal or a hire.
  assert.match(page, /counts\.data\?\.contracts \|\| counts\.data\?\.hires \? '\/market\/reviews\/count' : null/);
  const gates = page.match(/<WhenNear /g) ?? [];
  assert.equal(gates.length, 4);
  for (const card of ['BudgetFinder', 'CreatorTeam', 'DealActivity', 'ProfileAndEarly', 'Results']) {
    const at = page.indexOf(`<${card} `);
    assert.ok(at > 0 && page.lastIndexOf('<WhenNear', at) > page.lastIndexOf('</WhenNear>', at), `${card} waits`);
  }
  for (const card of ['ShopToday', 'BroughtYou', 'YourListings', 'WorkstationToday', 'MoreCreators']) {
    assert.match(page, new RegExp(`near\\(<${card} `), `${card} waits`);
  }
  assert.ok(!home.includes("useApi<{ items: { feature: string }[] }>"), 'the unused early-access read is gone');
  // A number on Home comes from the one read of numbers, not from a list fetched to be counted.
  const blocks = await read('../components/market-v2/SellerHome.tsx');
  const needs = blocks.slice(blocks.indexOf('export function ShopToday'), blocks.indexOf('export function BroughtYou'));
  assert.ok(needs.includes('home-needs') && !needs.includes('useApi'), 'Today in your shop reads nothing itself');
  for (const list of ['/market/contracts', '/hires', '/orders']) assert.ok(!home.includes(`'${list}'`), list);
});
