import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { MARKET_PUBLIC_ROUTES, marketBn, marketEn, profileChanges, STUDIO_SECTIONS, studioSection } from '../lib/market.ts';
import { SITE_PUBLIC_ROUTES } from '../lib/site-config.ts';
import { workspaceRoutes as workspaceRoutesOf } from '../workspace-routes.mjs';
import { homeHref, NAV, NETWORK_NAV, navFor, STUDIO_NAV } from '../lib/nav.ts';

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

const workspaceRoutes = workspaceRoutesOf(fileURLToPath(new URL('..', import.meta.url)));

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
  assert.match(routes, /topFolders\(join\(root, 'app', '\(app\)'\)\)/);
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

test('D4: the Network nav is exactly Home, Analytics (A1), five creator screens, Payments, Shop profile, Reviews, Settings', () => {
  const network = navFor('network');
  assert.equal(network, NETWORK_NAV);
  assert.deepEqual(hrefs(network), [
    '/home',
    '/analytics',
    '/creators/explore',
    '/creators/deals',
    '/creators/campaigns',
    '/creators/hires',
    '/creators/inbox',
    '/creators/money',
    '/creators/shop-profile',
    '/creators/reviews',
    '/creators/account',
  ]);
  // Hard rule 2: nothing from the Workstation in the Network.
  for (const href of hrefs(network)) {
    assert.ok(!hrefs(NAV).includes(href), `${href} is a Workstation screen`);
  }
});

test('D2: the Workstation keeps its navigation, without Creators, with "Risk check"', () => {
  assert.equal(navFor('workstation'), NAV);
  assert.ok(!hrefs(NAV).some((href) => href.startsWith('/creators') || href.startsWith('/studio') || href === '/home'));
  const risk = NAV.flatMap((group) => group.items).find((item) => item.href === '/network');
  assert.equal(risk.labelKey, 'nav.riskCheck');
});

test('D5: the Studio nav is exactly its eight screens', () => {
  const groups = navFor('studio');
  assert.equal(groups, STUDIO_NAV);
  assert.deepEqual(hrefs(groups), [
    '/studio',
    '/studio/opportunities',
    '/studio/brands',
    '/studio/work',
    '/studio/inbox',
    '/studio/earnings',
    '/studio/profile',
    '/studio/settings',
  ]);
});

test('D1: a seller lands on the Network, a creator on the Studio', () => {
  assert.equal(homeHref('CREATOR'), '/studio');
  assert.equal(homeHref('SELLER'), '/home');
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

test('the profile form sends only what the creator changed', () => {
  const saved = {
    handle: 'rima', display_name: 'Rima', bio_en: null, bio_bn: 'বায়ো', niches: ['a', 'b'], audience_districts: ['Dhaka'],
  };
  const draft = { handle: 'rima', display_name: 'Rima', bio_en: '', bio_bn: 'বায়ো', niches: ['b', 'a'], audience_districts: ['Dhaka'] };
  // An untouched handle would use up the one change in 30 days; two old niches would be refused.
  assert.deepEqual(profileChanges(saved, draft), {});
  assert.deepEqual(profileChanges(saved, { ...draft, handle: ' @rima.new ' }), { handle: 'rima.new' });
  assert.deepEqual(profileChanges(saved, { ...draft, handle: '' }), {});
  assert.deepEqual(profileChanges(saved, { ...draft, display_name: 'R', niches: ['a', 'b', 'c'], audience_districts: ['Dhaka', 'Feni'] }), {
    display_name: 'R', niches: ['a', 'b', 'c'], audience_districts: ['Dhaka', 'Feni'],
  });
  const page = readFileSync(new URL('../app/(app)/(studio)/studio/profile/page.tsx', import.meta.url), 'utf8');
  for (const part of [/data-testid="profile-handle"/, /picked=\{niches\}/, /picked=\{districts\}/]) assert.match(page, part);
});
