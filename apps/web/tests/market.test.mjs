import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { MARKET_PUBLIC_ROUTES, marketBn, marketEn, STUDIO_SECTIONS, studioSection } from '../lib/market.ts';
import { SITE_PUBLIC_ROUTES } from '../lib/site-config.ts';
import { CREATORS_ITEM, homeHref, NAV, navFor, STUDIO_NAV, visibleNav } from '../lib/nav.ts';

/**
 * V5 WP-M0.5: the workstation's marketplace doors.
 *
 * * The public network's route names never collide with a workspace route:
 *   the static site's `_redirects` (`scripts/site-build.mjs`) send every
 *   `(app)` folder (plus sign-in and reset-password) from ecomsbd.com to
 *   app.ecomsbd.com, so a public page with one of those names could never be
 *   reached on the apex.
 * * Navigation follows the workspace kind; a shop with the market off gets
 *   exactly the navigation it had (gate G-M0).
 */

const APP_GROUP = new URL('../app/(app)', import.meta.url);
const workspaceRoutes = [
  ...readdirSync(APP_GROUP, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name),
  'sign-in',
  'reset-password',
];

const hrefs = (groups) => groups.flatMap((group) => group.items.map((item) => item.href));

test('no public network or site route is a workspace route', () => {
  for (const name of [...MARKET_PUBLIC_ROUTES, ...SITE_PUBLIC_ROUTES]) {
    assert.ok(!workspaceRoutes.includes(name), `${name} would redirect to app.ecomsbd.com`);
  }
  // And the redirect list is still built from the (app) folders this test reads,
  // in the module the static site's _redirects use (step 2.5: the Next app no
  // longer serves the apex).
  const build = readFileSync(new URL('../scripts/site-build.mjs', import.meta.url), 'utf8');
  assert.match(build, /export function redirectsFile\(routes = workspaceRoutes\(\)\)/);
  const routes = readFileSync(new URL('../workspace-routes.mjs', import.meta.url), 'utf8');
  assert.match(routes, /readdirSync\(join\(root, 'app', '\(app\)'\)/);
  assert.match(routes, /'sign-in',\s*'reset-password'/);
});

test('every public site route is a static page in English and Bangla, and only that', () => {
  for (const name of SITE_PUBLIC_ROUTES) {
    for (const prefix of ['', 'bn/']) {
      // WP "Static public site": the page in the static export.
      const staticPage = new URL(`../app/(site)/${prefix}${name}/page.site.tsx`, import.meta.url);
      assert.doesNotThrow(() => readFileSync(staticPage), `${prefix}${name} has a static page`);
      // Step 2.5: no server-rendered copy in the app (its address there is a 301 to ecomsbd.com).
      const page = new URL(`../app/(site)/${prefix}${name}/page.tsx`, import.meta.url);
      assert.throws(() => readFileSync(page), `${prefix}${name} has no app page`);
    }
  }
});

test('the seller section and the Studio are workspace routes', () => {
  assert.ok(workspaceRoutes.includes('creators'));
  assert.ok(workspaceRoutes.includes('studio'));
});

test('a shop with the market off keeps exactly its navigation', () => {
  assert.equal(navFor('SELLER', false), NAV);
  assert.ok(!hrefs(NAV).includes('/creators'));
  assert.ok(!hrefs(NAV).some((href) => href.startsWith('/studio')));
});

test('a shop with the market on gets Creators in Grow, for market.view only', () => {
  const groups = navFor('SELLER', true);
  const grow = groups.find((group) => group.labelKey === 'nav.grow');
  assert.equal(grow.items[0], CREATORS_ITEM);
  assert.equal(CREATORS_ITEM.permission, 'market.view');
  assert.deepEqual(
    hrefs(groups).filter((href) => href !== '/creators'),
    hrefs(NAV),
    'nothing else moves',
  );
  const withoutMarket = new Set(['order.view', 'customer.view', 'product.view']);
  assert.ok(!hrefs(visibleNav(groups, withoutMarket)).includes('/creators'));
  assert.ok(hrefs(visibleNav(groups, new Set([...withoutMarket, 'market.view']))).includes('/creators'));
});

test('a creator workspace gets the Studio, whatever the flag', () => {
  for (const market of [true, false]) {
    const groups = navFor('CREATOR', market);
    assert.equal(groups, STUDIO_NAV);
    const all = hrefs(groups);
    // WP "Two personas": the Creator Studio's own navigation.
    assert.deepEqual(all.filter((href) => href.startsWith('/studio')), [
      '/studio',
      '/studio/opportunities',
      '/studio/brands',
      '/studio/work',
      '/studio/inbox',
      '/studio/earnings',
      '/studio/profile',
    ]);
    assert.ok(!all.includes('/orders') && !all.includes('/money') && !all.includes('/dashboard'));
  }
  assert.equal(homeHref('CREATOR'), '/studio');
  assert.equal(homeHref('SELLER'), '/dashboard');
});

test('a studio path names its section; an unknown one is the feed', () => {
  assert.equal(studioSection(undefined), '');
  assert.equal(studioSection(['earnings']), 'earnings');
  assert.equal(studioSection(['earnings', 'x']), 'earnings');
  assert.equal(studioSection(['admin']), '');
});

test('every market string is in English and Bangla', () => {
  assert.deepEqual(Object.keys(marketBn).sort(), Object.keys(marketEn).sort());
  for (const [key, value] of Object.entries(marketBn)) {
    assert.ok(value.trim().length > 0, key);
  }
  for (const key of ['nav.creators', 'nav.studioFeed', 'mkt.soonTitle']) {
    assert.match(marketBn[key], /[ঀ-৿]/, key);
  }
});
