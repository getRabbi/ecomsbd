import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

import {
  analyticsBn,
  analyticsEn,
  analyticsHref,
  backPerTaka,
  busiestCell,
  changeText,
  changeTone,
  csvPath,
  insightHref,
  nextEmptyStep,
  quadrant,
  readPeriod,
  reportPath,
  sortCreators,
} from '../lib/analytics.ts';
import { NAV, NETWORK_NAV } from '../lib/nav.ts';
import { NETWORK_ACTIONS } from '../lib/palette.ts';
import { creatorsTab, feedPath, kindLine, reasonText, sellerFeedBn, sellerFeedEn } from '../lib/seller-feed.ts';
import { SHELL_ROUTES, shellRewrites } from '../shell-routes.mjs';
import { workspaceRoutes } from '../workspace-routes.mjs';

const root = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const t = (table) => (key, vars = {}) => Object.entries(vars).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), table[key] ?? key);

test('A16/M4: every Analytics and feed string has English and Bangla', () => {
  for (const [en, bn] of [
    [analyticsEn, analyticsBn],
    [sellerFeedEn, sellerFeedBn],
  ]) {
    assert.deepEqual(Object.keys(bn).sort(), Object.keys(en).sort());
    for (const [key, value] of Object.entries(bn)) assert.ok(value.trim(), key);
  }
});

test('A3: period and listing live in the URL; 30 days by default', () => {
  assert.equal(readPeriod(null), 30);
  assert.equal(readPeriod('7'), 7);
  assert.equal(readPeriod('45'), 30);
  assert.equal(analyticsHref(30), '/analytics');
  assert.equal(analyticsHref(90, 'abc'), '/analytics?days=90&listing=abc');
  assert.equal(reportPath(7, 'abc'), '/market/seller/analytics?days=7&listing_id=abc');
  assert.equal(csvPath(30), '/market/seller/analytics/export.csv?days=30');
});

test('A5: changes read New, +%, points; lower cost is green', () => {
  assert.equal(changeText({ pct: null, points: null, new: true, good: null }, 'en'), 'New');
  assert.equal(changeText({ pct: 12, points: null, new: false, good: true }, 'en'), '+12%');
  assert.equal(changeText({ pct: -3, points: null, new: false, good: false }, 'en'), '−3%');
  assert.equal(changeText({ pct: null, points: -4, new: false, good: false }, 'en'), '−4 pts');
  assert.equal(changeText({ pct: 0, points: null, new: false, good: null }, 'en'), '');
  assert.equal(changeTone({ pct: -10, points: null, new: false, good: true }), 'good');
  assert.equal(backPerTaka(320), '৳3.20');
  assert.equal(backPerTaka(null), '—');
});

test('A8/A9: sorting keeps missing values last; quadrants at the median and 85%', () => {
  const rows = [
    { name: 'A', sales_paisa: 10, delivery_rate_bps: null, orders: 2 },
    { name: 'B', sales_paisa: 30, delivery_rate_bps: 9000, orders: 9 },
    { name: 'C', sales_paisa: 20, delivery_rate_bps: 7000, orders: 6 },
  ];
  assert.deepEqual(sortCreators(rows, 'sales_paisa').map((r) => r.name), ['B', 'C', 'A']);
  assert.deepEqual(sortCreators(rows, 'delivery_rate_bps', false).map((r) => r.name), ['C', 'B', 'A']);
  assert.equal(quadrant({ orders: 9, delivery_rate_bps: 9000 }, 7), 'STAR');
  assert.equal(quadrant({ orders: 6, delivery_rate_bps: 9000 }, 7), 'PROMISING');
  assert.equal(quadrant({ orders: 9, delivery_rate_bps: 7000 }, 7), 'CHECK_RETURNS');
  assert.equal(quadrant({ orders: 6, delivery_rate_bps: 7000 }, 7), 'QUIET');
  assert.equal(quadrant({ orders: 4, delivery_rate_bps: 10000 }, 7), 'TOO_EARLY');
});

test('A11/A14/A4: heatmap summary, empty-state next step, insight actions', () => {
  assert.deepEqual(busiestCell([[0, 2], [5, 1]]), { weekday: 0, slot: 1, orders: 5 });
  assert.equal(busiestCell([[0, 0]]), null);
  assert.equal(nextEmptyStep(false, false), 0);
  assert.equal(nextEmptyStep(true, false), 1);
  assert.equal(nextEmptyStep(true, true), 2);
  assert.equal(insightHref({ code: 'TOO_FEW', params: {}, action: { kind: 'PERIOD', days: 90 } }, 30), '/analytics?days=90');
  assert.equal(insightHref({ code: 'BRIEF', params: {}, action: { kind: 'BRIEF_TIP' } }, 30), null);
});

test('A1: /analytics is a static (seller) page, under Home in the network nav only', () => {
  assert.ok(existsSync(join(root, 'app', '(app)', '(seller)', 'analytics', 'page.tsx')));
  assert.ok(workspaceRoutes(root).includes('analytics'));
  // Not caught by a shell rewrite or a catch-all.
  assert.ok(!SHELL_ROUTES.some((r) => '/analytics'.startsWith(`${r.prefix}/`) || r.prefix === '/analytics'));
  assert.ok(!shellRewrites().some((r) => r.source.startsWith('/analytics')));
  const walk = (dir) =>
    readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? [e.name, ...walk(join(dir, e.name))] : []));
  assert.ok(!walk(join(root, 'app')).some((name) => name.startsWith('[...') || name.startsWith('[[...')));
  assert.deepEqual(NETWORK_NAV[0].items.map((i) => i.href), ['/home', '/analytics']);
  assert.ok(!NAV.flatMap((g) => g.items).some((i) => i.href === '/analytics'));
  assert.ok(NETWORK_ACTIONS.some((a) => a.href === '/analytics'));
  assert.match(read('components/market-v2/SellerHome.tsx'), /href="\/analytics\?days=7"/);
  assert.match(read('components/listings/ListingSeller.tsx'), /\/analytics\?listing=/);
});

test('M1: Creators opens on the feed; Recommended folds into For you', () => {
  assert.equal(creatorsTab(null), 'for_you');
  assert.equal(creatorsTab('recommended'), 'for_you');
  assert.equal(creatorsTab('new'), 'new');
  assert.equal(creatorsTab('search'), 'search');
  assert.equal(feedPath('for_you', 'abc'), '/discovery/seller/feed?surface=for_you&cursor=abc');
  assert.match(read('app/(app)/(seller)/home/page.tsx'), /<CreatorsForYou feed=\{marketView \? feed : null\}/);
  assert.match(read('app/(app)/(studio)/studio/page.tsx'), /<AffiliateProducts feed=\{useApi<DealFeed>\('\/discovery\/feed', \{ surface: 'for_you', platform: 'web' \}\)\} contracts=\{contracts\}/);
});

test('M4: reasons and card lines come only from the API params', () => {
  const tt = t(sellerFeedEn);
  assert.equal(reasonText({ code: 'MATCH', params: { pct: 82 } }, tt), '82% match with your listing');
  assert.equal(reasonText({ code: 'DISTRICTS', params: { districts: ['Dhaka', 'Gazipur'] } }, tt), 'Their audience lives where your buyers do: Dhaka, Gazipur');
  assert.equal(reasonText({ code: 'UNKNOWN', params: {} }, tt), '');
  assert.equal(kindLine({ kind: 'POST_SOLD', position: 1, params: { delivered: 6, days: 7 } }, tt), 'A post that sold: 6 delivered in 7 days');
  assert.equal(kindLine({ kind: 'LOOKALIKE', position: 1, params: { like: 'Rima' } }, tt), 'Like your best creator, Rima');
});

test('A16/M6: charts have a text summary; hide has Undo on both sides', () => {
  const charts = read('components/analytics/Charts.tsx');
  assert.match(charts, /role="img"/);
  assert.match(charts, /<figcaption/);
  const feed = read('components/market/SellerFeed.tsx');
  assert.match(feed, /act\(subject, 'unhide'\)/);
  assert.match(feed, /SELLER_CARD_EVENTS/);
});

test('M4: a creator deal card has "Why this?" with its reasons in plain words, like a seller card', () => {
  const studio = read('components/market/StudioFeed.tsx');
  assert.match(studio, /t\('sf\.whyThis'\)/);
  assert.match(studio, /data-testid="why-this"/);
  assert.match(studio, /item\.reason_chips\.map\(\(chip\) => chipText\(chip, locale\)\)/);
});

test('A16: the Analytics tables scroll inside their cards at 360 px (the real wrapper class, page children may shrink)', () => {
  const page = read('components/analytics/SellerAnalytics.tsx');
  assert.doesNotMatch(page, /table-wrap/);
  assert.equal((page.match(/className="tablewrap/g) ?? []).length, 2);
  assert.match(page, /className="content stack analyticspage"/);
  const css = read('app/globals.css');
  assert.match(css, /\.tablewrap \{\s*overflow-x: auto;/);
  assert.match(css, /\.analyticspage > \* \{ min-width: 0; \}/);
});

test('A7/A8: funnel steps and the creator cell stack label, number and note (no run-together text)', () => {
  const css = read('app/globals.css');
  assert.match(css, /\.analyticspage \.funnel > li \{ display: grid;/);
  assert.match(css, /\.analyticspage \.table__sub \{ display: block; \}/);
});
