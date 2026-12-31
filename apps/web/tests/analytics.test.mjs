import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

import {
  analyticsBn,
  analyticsEn,
  busiestCell,
  csvPath,
  readPeriod,
  reportPath,
  sortCreators,
} from '../lib/analytics.ts';
import { NAV, NETWORK_NAV } from '../lib/nav.ts';
import { NETWORK_ACTIONS } from '../lib/palette.ts';
import { cardsOf, heat, moved, others, pointsOf, share, stepsOf, weeks } from '../lib/seller-analytics.ts';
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
  assert.equal(reportPath(7, 'abc'), '/market/seller/analytics?days=7&listing_id=abc');
  assert.equal(csvPath(30), '/market/seller/analytics/export.csv?days=30');
});

const day = (n, sales, orders = 1) => ({ day: `2026-12-${String(n).padStart(2, '0')}`, sales_paisa: sales, orders, commission_paisa: sales / 10 });
const words = { name: (iso) => `on ${iso}`, short: (iso) => iso.slice(8) };

test('S7: the running total stands beside the period before, a day without orders keeps the line', () => {
  const report = { days: 7, daily: [day(1, 100), day(2, 0, 0), day(3, 50)], daily_before: [day(1, 20), day(2, 20), day(3, 20)] };
  const total = pointsOf(report, 'sales', 'total', words);
  assert.deepEqual(total.map((p) => p.value), [100, 100, 150]);
  assert.deepEqual(total.map((p) => p.before), [20, 40, 60]);
  const bars = pointsOf(report, 'orders', 'bars', words);
  assert.deepEqual(bars.map((p) => [p.value, p.before]), [[1, undefined], [0, undefined], [1, undefined]]);
  // Nothing at all, and a single day.
  assert.deepEqual(pointsOf({ days: 7, daily: [], daily_before: [] }, 'sales', 'total', words), []);
  assert.deepEqual(pointsOf({ days: 7, daily: [day(1, 5)], daily_before: [] }, 'sales', 'total', words).map((p) => [p.value, p.before]), [[5, undefined]]);
});

test('S7: at 90 days a point is a week, and no taka is lost', () => {
  const rows = Array.from({ length: 90 }, (_, i) => day((i % 28) + 1, i));
  const grouped = weeks(rows);
  assert.equal(grouped.length, 13);
  const sum = (list) => list.reduce((all, one) => all + one.sales_paisa, 0);
  assert.equal(sum(grouped), sum(rows));
  assert.equal(rows[0].sales_paisa, 0, 'the days themselves stay');
  assert.equal(stepsOf(rows, 30).length, 90);
  assert.equal(stepsOf(rows, 90).length, 13);
});

test('S7: changes, bars and the week by colour', () => {
  assert.deepEqual([moved(120, 100), moved(80, 100), moved(5, 0), moved(0, 0)], [20, -20, null, null]);
  assert.deepEqual([share(0, 10), share(1, 1_500), share(10, 10), share(5, 0)], [0, 2, 100, 0]);
  assert.deepEqual([heat(0, 9), heat(1, 9), heat(9, 9), heat(1, 0)], [0, 1, 5, 0]);
});

test('S7: a card knows its creator and compares with the others; the best time has its own place', () => {
  const rows = [
    { creator_tenant_id: 'a', name: 'A', returned: 4, finished: 12 },
    { creator_tenant_id: 'b', name: 'B', returned: 5, finished: 36 },
  ];
  const cards = cardsOf({ creators: rows, insights: [{ code: 'BEST_TIME', params: {}, action: { kind: 'X' } }, { code: 'CREATOR_CHECK', params: { creator: 'A' }, action: { kind: 'OPEN_CREATOR', creator_tenant_id: 'a' } }, { code: 'RISING', params: { creator: 'B' }, action: { kind: 'X' } }, { code: 'TOO_FEW', params: { orders: 2 }, action: { kind: 'PERIOD' } }] });
  assert.deepEqual(cards.map((card) => [card.insight.code, card.creator?.name ?? null]), [['CREATOR_CHECK', 'A'], ['RISING', 'B'], ['TOO_FEW', null]]);
  assert.deepEqual(others(rows, rows[0]), { back: 5, finished: 36 });
});

test('A8: sorting keeps missing values last', () => {
  const rows = [
    { name: 'A', sales_paisa: 10, delivery_rate_bps: null, orders: 2 },
    { name: 'B', sales_paisa: 30, delivery_rate_bps: 9000, orders: 9 },
    { name: 'C', sales_paisa: 20, delivery_rate_bps: 7000, orders: 6 },
  ];
  assert.deepEqual(sortCreators(rows, 'sales_paisa').map((r) => r.name), ['B', 'C', 'A']);
  assert.deepEqual(sortCreators(rows, 'delivery_rate_bps', false).map((r) => r.name), ['C', 'B', 'A']);
});

test('A11: the busiest cell of the week', () => {
  assert.deepEqual(busiestCell([[0, 2], [5, 1]]), { weekday: 0, slot: 1, orders: 5 });
  assert.equal(busiestCell([[0, 0]]), null);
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
  assert.match(read('components/seller/home/SellerHome.tsx'), /href="\/analytics"/);
  assert.match(read('components/listings/ListingSeller.tsx'), /\/analytics\?listing=/);
});

test('M1: Creators opens on the feed; Recommended folds into For you', () => {
  assert.equal(creatorsTab(null), 'for_you');
  assert.equal(creatorsTab('recommended'), 'for_you');
  assert.equal(creatorsTab('new'), 'new');
  assert.equal(creatorsTab('search'), 'search');
  assert.equal(feedPath('for_you', 'abc'), '/discovery/seller/feed?surface=for_you&cursor=abc');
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

test('A16/M6: the chart reads its values out; hide has Undo on both sides', () => {
  const chart = read('components/seller/SellerChart.tsx');
  assert.match(chart, /aria-valuetext=/);
  assert.match(chart, /onKeyDown=\{walk\}/);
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
