import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { homeHref, NAV, navFor, networkNav } from '../lib/nav.ts';
import {
  accessFeature,
  creatorResults,
  dealFeeSaving,
  hasResults,
  setupSteps,
  showModeSwitch,
} from '../lib/seller-home.ts';

/** WP-S5: Seller Home, NETWORK_SIMPLE navigation and the Network | Business switch. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const hrefs = (groups) => groups.flatMap((group) => group.items.map((item) => item.href));

test('Network mode shows the creator network whether or not the shop is approved (WP "Two personas")', () => {
  const expected = [
    '/home',
    '/creators/explore',
    '/creators/deals',
    '/creators/campaigns',
    '/creators/hires',
    '/creators/inbox',
    '/money',
    '/orders',
    '/couriers',
    '/team',
    '/settings',
  ];
  assert.deepEqual(hrefs(networkNav()), expected);
  for (const [market, hire] of [[false, false], [true, false], [true, true]]) {
    assert.deepEqual(hrefs(navFor('SELLER', market, hire, 'NETWORK_SIMPLE')), expected);
  }
  // Browsing needs no market permission (listed only once the market is on).
  assert.ok(networkNav()[0].items.slice(0, 6).every((item) => item.permission === undefined));
});

test('a FULL shop keeps exactly the navigation it had', () => {
  assert.equal(navFor('SELLER', false), NAV);
  assert.equal(navFor('SELLER', false, false, 'FULL'), NAV);
  assert.equal(homeHref('SELLER'), '/dashboard');
  assert.equal(homeHref('SELLER', 'NETWORK_SIMPLE'), '/home');
  // A Studio never takes the shop modes.
  assert.equal(homeHref('CREATOR', 'NETWORK_SIMPLE'), '/studio');
  assert.ok(hrefs(navFor('CREATOR', true, false, 'NETWORK_SIMPLE')).every((href) => href.startsWith('/studio') || href === '/team'));
});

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
  const contracts = [
    { status: 'ACTIVE', counterpart: { handle: 'rima' } },
    { status: 'PAUSED', counterpart: { handle: 'rima' } },
    { status: 'ACTIVE', counterpart: { handle: 'tanvir' } },
    { status: 'ENDED', counterpart: { handle: 'old' } },
  ];
  const statements = {
    OPEN: { count: 1, amount_paisa: 10_000 },
    OVERDUE: { count: 1, amount_paisa: 2_500 },
    SETTLED: { count: 2, amount_paisa: 40_000 },
    PAID_MARKED: { count: 1, amount_paisa: 5_000 },
  };
  const results = creatorResults(statements, contracts, 1);
  assert.deepEqual(results, { creators: 2, payablePaisa: 12_500, paidPaisa: 45_000, hires: 1 });
  assert.equal(hasResults(results), true);
  assert.equal(hasResults(creatorResults(undefined, [], 0)), false);
});

const fees = {
  market_seller_bps: { free: 1000, starter: 700, pro: 500 },
  hire_seller_bps: { free: 1000, starter: 800, pro: 600 },
  hire_creator_bps: 500,
  market_creator_bps: 0,
  market_promo: null,
};

test('the plan upsell names the real fee saving, and only when there is one', () => {
  assert.deepEqual(dealFeeSaving(fees, 'free', true), { fromBps: 1000, toBps: 700 });
  // Free launch (plans not on sale), a paid plan, a launch offer, or no saving: nothing.
  assert.equal(dealFeeSaving(fees, 'free', false), null);
  assert.equal(dealFeeSaving(fees, 'starter', true), null);
  assert.equal(dealFeeSaving({ ...fees, market_promo: { bps: 500, until: '2027-01-31' } }, 'free', true), null);
  assert.equal(dealFeeSaving({ ...fees, market_seller_bps: { free: 700, starter: 700, pro: 500 } }, 'free', true), null);
  assert.equal(dealFeeSaving(null, 'free', true), null);
});

test('?access= takes only a seller feature the API accepts', () => {
  assert.equal(accessFeature('?access=commission'), 'commission');
  assert.equal(accessFeature('?access=views_youtube'), 'views_youtube');
  for (const search of ['', '?access=escrow', '?access=creator', '?access=../x']) assert.equal(accessFeature(search), null);
});

const shop = (extra = {}) => ({ id: 'a', name: 'A', role: 'OWNER', onboarding_complete: true, kind: 'SELLER', ...extra });
const me = (extra = {}) => ({ user_id: 'u', tenants: [], permissions: [], ...extra });

test('Network | Business shows only where it means something', () => {
  // Every shop from before the site: no change.
  assert.equal(showModeSwitch(me(), shop()), false);
  assert.equal(showModeSwitch(me(), shop({ workspace_mode: 'NETWORK_SIMPLE' })), true);
  assert.equal(showModeSwitch(me({ market_available: true }), shop()), true);
  assert.equal(showModeSwitch(me({ signup_intent: 'SELLER' }), shop()), true);
  assert.equal(showModeSwitch(me({ market_available: true }), shop({ kind: 'CREATOR' })), false);
  assert.equal(showModeSwitch(null, shop()), false);
});

test('Seller Home, the switch and the guided setup are wired to the API', async () => {
  const home = await read('../app/(app)/(seller)/home/page.tsx');
  assert.match(home, /change\('FULL', '\/dashboard\?setup=business'\)/);
  assert.match(home, /api\s*\.post\('\/early-access', \{ feature \}\)/);
  const mode = await read('../components/WorkspaceMode.tsx');
  assert.match(mode, /api\.patch\('\/workspace\/mode', \{ mode: next \}\)/);
  const dashboard = await read('../app/(app)/(workstation)/dashboard/page.tsx');
  assert.match(dashboard, /else if \(network\) router\.replace\('\/home'\)/);
  assert.match(dashboard, /<BusinessSetup \/>/);
  const gate = await read('../components/ShopSetup.tsx');
  assert.match(gate, /trimmed=\{me\.signup_intent === 'SELLER'\}/);
});

test('the Business card shows the home page dashboard preview, labelled as a sample', async () => {
  const home = await read('../app/(app)/(seller)/home/page.tsx');
  assert.match(home, /import \{ DashboardPreview, PreviewChip \} from '@\/components\/site\/Specimens'/);
  assert.match(home, /<PreviewChip locale=\{locale\} shop \/>/);
  assert.match(home, /<DashboardPreview locale=\{locale\} \/>/);
  // The site's colour tokens reach the preview without the page frame (.site sets min-height: 100vh).
  const css = await read('../components/site/site.module.css');
  assert.match(css, /^\.site,\n\.embed \{\n  --ink:/m);
  assert.match(css, /^\.embed \{\n  display: grid;/m);
});

test('a mode the API confirmed shows at once, until /me answers again', async () => {
  const { shownShop, workspaceMode } = await import('../lib/me.ts');
  const answer = me({ tenant_id: 'a', tenants: [shop({ workspace_mode: 'NETWORK_SIMPLE' }), shop({ id: 'b' })] });
  assert.equal(workspaceMode(shownShop(answer, null)), 'NETWORK_SIMPLE');
  const noted = { base: answer, tenantId: 'a', mode: 'FULL' };
  assert.equal(workspaceMode(shownShop(answer, noted)), 'FULL');
  // The next answer of /me replaces it (whatever it says), and it never moves to another shop.
  const next = me({ tenant_id: 'a', tenants: [shop({ workspace_mode: 'NETWORK_SIMPLE' })] });
  assert.equal(workspaceMode(shownShop(next, noted)), 'NETWORK_SIMPLE');
  assert.equal(workspaceMode(shownShop(answer, { ...noted, tenantId: 'b' })), 'NETWORK_SIMPLE');
  assert.equal(shownShop(null, noted), null);
});

test('Turn on: the new mode is shown before the page changes (site release rollback 2026-12-10)', async () => {
  const mode = await read('../components/WorkspaceMode.tsx');
  assert.match(mode, /await api\.patch\('\/workspace\/mode', \{ mode: next \}\);[\s\S]*?noteMode\(next\);\s*reload\(\);\s*router\.push\(landOn\);/);
  const shopFile = await read('../lib/shop.tsx');
  assert.match(shopFile, /const current = shownShop\(data, noted\);/);
});
