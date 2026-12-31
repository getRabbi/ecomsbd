import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { takeHref } from '../lib/discovery.ts';
import * as mv from '../lib/market-v2.ts';
import { marketV2Bn, marketV2En } from '../lib/market-v2-strings.ts';
import { draftDue, openJobs } from '../lib/studio-home.ts';

/** Marketplace V2 (docs/build/MARKETPLACE_V2_PROMPT.md): the pure helpers and what the screens promise. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const parts = readdirSync(new URL('../components/market-v2/', import.meta.url));
const t = (key, vars = {}) => Object.entries(vars).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, String(value)), marketV2En[key] ?? key);
const vars = (text) => [...text.matchAll(/\{(\w+)[^}]*\}/g)].map((m) => m[1]).sort().filter((name, i, all) => name !== all[i - 1]);

test('EN and BN say the same things, in Bangla letters, with the same values', () => {
  assert.deepEqual(Object.keys(marketV2Bn), Object.keys(marketV2En));
  for (const [key, value] of Object.entries(marketV2Bn)) {
    if (/\p{L}/u.test(value.replace(/\{[^}]*\}/g, ''))) assert.match(value, /[ঀ-৿]/, key);
    for (const name of vars(value)) assert.ok(vars(marketV2En[key]).includes(name), `${key}: {${name}}`);
  }
  // D11: no "she" or "he" about a creator.
  for (const [key, value] of Object.entries(marketV2En)) assert.doesNotMatch(value, /\b(she|her|hers|he|his|him)\b/i, key);
});

test('short numbers in both languages', () => {
  assert.equal(mv.shortCount(128_400, 'en'), '128.4K');
  assert.equal(mv.shortCount(999_960, 'en'), '1M');
  assert.equal(mv.shortCount(12, 'en'), '12');
  assert.equal(mv.shortCount(128_400, 'bn'), '১.২৮ লাখ');
  assert.equal(mv.shortCount(42_600, 'bn'), '৪২.৬ হাজার');
});

test('platform names stay in English letters, whatever the API calls them', () => {
  for (const code of ['facebook_page', 'FACEBOOK_PAGE', 'FACEBOOK']) assert.equal(mv.platformLabel(code), 'Facebook');
  assert.equal(mv.platformLabel('youtube'), 'YouTube');
  assert.equal(mv.platformLabel('OTHER'), '');
});

const card = (extra = {}) => ({
  handle: 'maya', display_name: 'Maya Rahman', avatar_urls: [], niches: ['FASHION'], level: 3, rating: null,
  delivered_band: null, stats: [], rate_from_paisa: null, availability: null, reasons: [], ...extra,
});
const stat = (extra) => ({ platform: 'youtube', title: null, handle: null, url: 'x', followers: 10, median_views: null, engagement_bps: null, source: 'L0', read_at: null, ...extra });

test('an older API without the new fields still makes a card, with nothing invented (D1)', () => {
  const plain = mv.fromExplore(card());
  assert.deepEqual([plain.prices, plain.views, plain.followers, plain.band, plain.onTimeBps, plain.review, plain.hireOpen], [{}, null, null, null, null, null, false]);
  assert.equal(mv.shownPrice(plain), null);
  const feed = mv.fromFeed({ creator_tenant_id: 'x', handle: 'm', name: 'M', avatar_url: null, level: 1, niches: [], audience_districts: [], channels: [{ platform: 'YOUTUBE', followers: 900, verified: true }] });
  assert.deepEqual([feed.platform, feed.followers, feed.verified, feed.views], ['YOUTUBE', 900, true, null]);
});

test('a card leads with a checked channel; its mark is only for a checked one', () => {
  const made = mv.fromExplore(card({ stats: [stat({ followers: 9_000, median_views: 9_000 }), stat({ platform: 'tiktok', source: 'L2', followers: 500, median_views: 40 })] }));
  assert.deepEqual([made.platform, made.followers, made.verified], ['tiktok', 500, true]);
  assert.equal(mv.fromExplore(card({ stats: [stat({})] })).verified, false);
});

test('the price box: the picked format, "not offered", or the Reel price, then the cheapest', () => {
  const prices = { SHORT_VIDEO: 450_000, STORY_SET: 120_000 };
  assert.deepEqual(mv.shownPrice({ prices, fromPaisa: null }), { format: 'SHORT_VIDEO', paisa: 450_000 });
  assert.deepEqual(mv.shownPrice({ prices, fromPaisa: null }, 'STORY_SET'), { format: 'STORY_SET', paisa: 120_000 });
  assert.deepEqual(mv.shownPrice({ prices, fromPaisa: null }, 'LIVE_SELLING'), { format: 'LIVE_SELLING', paisa: null });
  assert.deepEqual(mv.shownPrice({ prices: { STORY_SET: 120_000 }, fromPaisa: null }), { format: 'STORY_SET', paisa: 120_000 });
  assert.equal(mv.shownPrice({ prices: {}, fromPaisa: null }, 'STORY_SET'), null);
});

test('one shape for every pricing model, as funding_paisa in the API', () => {
  assert.deepEqual(mv.packagePrice({ model: 'FLAT', price_paisa: 450_000 }), { basis: 'TOTAL', paisa: 450_000, fundingPaisa: 450_000, capPaisa: null, plusCommission: false });
  assert.deepEqual(mv.packagePrice({ model: 'CPM', rate_per_1000_paisa: 11_000, cap_paisa: 800_000 }), { basis: 'VIEWS', paisa: 11_000, fundingPaisa: 800_000, capPaisa: 800_000, plusCommission: false });
  assert.equal(mv.packagePrice({ model: 'CPC', rate_per_click_paisa: 500, cap_paisa: 90_000 }).basis, 'CLICKS');
  assert.deepEqual(mv.packagePrice({ model: 'HYBRID', base: { model: 'FLAT', price_paisa: 700_000 } }), { basis: 'TOTAL', paisa: 700_000, fundingPaisa: 700_000, capPaisa: null, plusCommission: true });
  assert.deepEqual(mv.packagePrice({ model: 'COMMISSION' }), { basis: 'DELIVERY', paisa: null, fundingPaisa: 0, capPaisa: null, plusCommission: true });
});

test('"A fair price" only with a real range', () => {
  const range = { status: 'OK', basis: 'PRICES', niche: null, low_paisa: 300_000, mid_paisa: 450_000, high_paisa: 600_000 };
  assert.deepEqual(mv.fairMark(450_000, range), { at: 50, word: 'mv.fair.ok' });
  assert.deepEqual(mv.fairMark(100_000, range), { at: 0, word: 'mv.fair.low' });
  assert.deepEqual(mv.fairMark(900_000, range), { at: 100, word: 'mv.fair.high' });
  assert.equal(mv.fairMark(450_000, { ...range, status: 'NOT_ENOUGH_DATA' }), null);
  assert.equal(mv.fairMark(450_000, null), null);
});

const today = (id, extra = {}) => ({ id, source: 'POST', kind: 'NEW_PRODUCT', line: 'Hello', text: null, params: {}, mine: false, ...extra });

test('Today: own cards first; a single card of somebody else is no rail (D8)', () => {
  assert.deepEqual(mv.railCards([today('a'), today('me', { mine: true })]).map((c) => c.id), ['me', 'a']);
  assert.deepEqual(mv.railCards([today('a')]), []);
  assert.deepEqual(mv.railCards([today('me', { mine: true })]).map((c) => c.id), ['me']);
});

test('Today: the words of an automatic card are made from real numbers, as a band', () => {
  const words = mv.cardWords(today('s', { source: 'AUTO', kind: 'SOLD', params: { band: '10+', platform: 'FACEBOOK_PAGE', days: 7 } }), t);
  assert.equal(words.line, '10+ delivered from one video');
  assert.match(words.text, /7 days after one Facebook post/);
  assert.equal(mv.cardWords(today('p'), t).line, 'Hello');
});

test('Today: what was opened is remembered on this device for two weeks, then forgotten', () => {
  const kept = mv.markSeen(null, 'a', 1_000);
  assert.deepEqual(Object.keys(mv.readSeen(kept, 2_000)), ['a']);
  assert.deepEqual(mv.readSeen(kept, 1_000 + 15 * 86_400_000), {});
  assert.deepEqual(mv.readSeen('not json'), {});
});

test('matches: the next set is a time in Dhaka, never a countdown (D9)', () => {
  const next = '2026-12-28T03:00:00Z';
  assert.equal(mv.nextTime(next, 'en'), '9 AM');
  assert.equal(mv.nextTime(next, 'bn'), 'সকাল ৯টা');
  assert.equal(mv.nextIsToday(next, new Date('2026-12-27T10:00:00Z')), false);
  assert.equal(mv.nextIsToday(next, new Date('2026-12-27T19:00:00Z')), true);
  assert.equal(mv.matchPercent({ why: [{ code: 'MATCH', params: { pct: 94 } }] }), 94);
  assert.equal(mv.matchPercent({ why: [] }), null);
  assert.doesNotMatch(read('components/market-v2/MatchDeck.tsx'), /setInterval|setTimeout/);
});

test('compare: the better number is green only when there is a difference; an unknown one is never best', () => {
  const one = card({ handle: 'a', delivered_band: '100+', median_views: 40_000, deals: { SHORT_VIDEO: { price_paisa: 1, total_paisa: 517_500, per_1000_views_paisa: 12_900 } } });
  const two = card({ handle: 'b', median_views: 40_000, deals: { SHORT_VIDEO: { price_paisa: 1, total_paisa: 437_000, per_1000_views_paisa: null } } });
  const rows = Object.fromEntries(mv.compareRows([one, two], 'SHORT_VIDEO').map((row) => [row.key, row]));
  assert.deepEqual(rows.price.best, [false, true]);
  assert.deepEqual(rows.views.best, [false, false]);
  assert.deepEqual(rows.cpm, { key: 'cpm', values: [12_900, null], best: [false, false] });
  assert.equal(rows.rating, undefined);
  const reach = (n) => ({ stats: [stat({ followers: n })] });
  const followers = mv.compareRows([{ ...one, ...reach(42_000) }, { ...two, ...reach(9_000) }], 'SHORT_VIDEO').find((row) => row.key === 'followers');
  assert.deepEqual(followers, { key: 'followers', values: [42_000, 9_000], best: [true, false] });
  assert.equal(mv.compareFormat([one, two], null), 'SHORT_VIDEO');
  assert.equal(mv.compareFormat([one, two], 'STORY_SET'), 'STORY_SET');
});

test('niche chips come from the creators on the page', () => {
  assert.deepEqual(mv.nichesOf([{ niches: ['A', 'B'] }, { niches: ['B'] }], 1), ['B']);
});

test('a profile takes `profile` first and falls back to `channel` of an older API (D3)', () => {
  const pack = (id, format, paisa) => ({ id, title: null, format, platform: null, terms: { model: 'FLAT', price_paisa: paisa }, delivery_days: 5, revisions: 2, extras: {} });
  const channel = { stats: [stat({ source: 'L1', followers: 7 })], videos: [], video_count: 0, rate_card: { packages: [pack('1', 'SHORT_VIDEO', 9), pack('2', 'SHORT_VIDEO', 5)] }, rate_from_paisa: 5, availability: null, about: null, media_kit: false };
  const page = { handle: 'maya', display_name: 'Maya', avatar_urls: [], niches: [], level: 1, delivered_band: null, channel: null, profile: channel, hire_open: false };
  assert.deepEqual([mv.fromPage(page).prices, mv.fromPage(page).hireOpen, mv.fromPage(page).verified], [{ SHORT_VIDEO: 5 }, false, true]);
  assert.equal(mv.fromPage({ ...page, profile: undefined, hire_open: undefined, channel }).hireOpen, true);
  assert.equal(mv.sourceKey({ source: 'L2', read_at: '2026-12-24' }), 'mv.p.src.checked');
  assert.equal(mv.sourceKey({ source: 'L0', read_at: null }), 'mv.p.src.told');
  assert.equal(mv.sourceKey({ source: 'SUPPORT', read_at: null }), 'mv.p.src.support');
});

test('no fee, percentage of a price or split payment is written into the web app (D4, D5)', () => {
  assert.equal(mv.PAYMENT_STEPS_OPEN, false);
  const panel = read('components/market-v2/HirePanel.tsx');
  assert.match(panel, /'\/hires\/quote'/);
  assert.match(panel, /'\/promotions\/quote'/);
  assert.match(panel, /const hiring = creator\.hireOpen && featureOpen\(me, 'direct_hire'\) && can\('hire\.manage'\);/);
  for (const file of parts.filter((name) => name.endsWith('.tsx'))) {
    assert.doesNotMatch(read(`components/market-v2/${file}`), /fee_bps \*|\* 1\.15|0\.15|1500 \/ 10000/, file);
  }
});

test('Today opens and reports through the API; the viewer and the form load when needed (D8)', () => {
  const rail = read('components/market-v2/TodayRail.tsx');
  assert.match(rail, /dynamic\(\(\) => import\('\.\/TodayViewer'\)/);
  assert.match(rail, /dynamic\(\(\) => import\('\.\/TodayComposer'\)/);
  assert.match(rail, /api\.post\(`\/market\/today\/\$\{card\.id\}\/report`, \{ reason \}\);\s*remove\(card\);/);
  assert.match(read('components/market-v2/SellerToday.tsx'), /type: 'open', creator_tenant_id: card\.by\.id, surface: 'seller_today'/);
});

test('the stylesheet: every class used is there, blur only where D12 allows, calm for who asks', () => {
  const css = read('components/market-v2/market-v2.css').replace(/\/\*[\s\S]*?\*\//g, '');
  const files = [...parts.filter((name) => name.endsWith('.tsx')).map((name) => `components/market-v2/${name}`), 'components/market/SellerFeed.tsx', 'app/(app)/(seller)/home/page.tsx', 'app/(app)/(seller)/creators/explore/page.tsx', 'app/(app)/(seller)/creators/profile/page.tsx', 'app/(app)/(seller)/creators/shop-profile/page.tsx', 'app/(app)/(studio)/studio/page.tsx', 'app/(app)/(studio)/studio/brands/page.tsx'];
  const missing = new Set();
  for (const file of files) {
    for (const [, name] of read(file).matchAll(/[\s"'`](mv-[a-z][\w-]*)/g)) if (!css.includes(`.${name}`)) missing.add(name);
  }
  assert.deepEqual([...missing], []);
  const blurred = [...css.matchAll(/([^{}]+)\{[^{}]*backdrop-filter: blur/g)].map((m) => m[1].trim());
  assert.deepEqual(blurred.sort(), ['.mv-bar', '.mv-viewer::backdrop']);
  assert.match(css, /prefers-reduced-motion: reduce/);
  assert.match(css, /prefers-reduced-transparency: reduce/);
});

test('waiting for the creator: only what is there, and what a shop waits for comes first', () => {
  const none = { orders_week: 0, unread: 0, unread_from: null, invites: 0, contracts: 0, hires: 0, offers: 0, drafts: 0, draft_title: null, draft_due_at: null, statements: 0, milestones: 0 };
  assert.deepEqual(openJobs(null, undefined), []);
  assert.deepEqual(openJobs(none, 0), []);
  assert.deepEqual(openJobs({ ...none, unread: 2, drafts: 1, statements: 1, invites: 3 }, 1).map((job) => [job.key, job.count]), [['draft', 1], ['message', 2], ['statement', 1], ['invite', 3], ['review', 1]]);
  for (const job of openJobs({ ...none, unread: 1, drafts: 1, statements: 1, milestones: 1, invites: 1, offers: 1 }, 1)) {
    assert.match(job.href, /^\/studio\//);
    assert.ok(marketV2En[`mv.w.${job.key}.cta`] && marketV2En[`mv.w.${job.key}.sub`], job.key);
  }
});

test('a draft is due by the calendar in Dhaka, not by hours', () => {
  // 23:30 in Dhaka on 28 December.
  const now = new Date('2026-12-28T17:30:00Z');
  assert.equal(draftDue(null, now), 'open');
  assert.equal(draftDue('2026-12-28T17:00:00Z', now), 'late');
  assert.equal(draftDue('2026-12-28T17:50:00Z', now), 'today');
  assert.equal(draftDue('2026-12-28T18:30:00Z', now), 'tomorrow');
  assert.equal(draftDue('2026-12-30T04:00:00Z', now), 'on');
  for (const when of ['open', 'late', 'today', 'tomorrow', 'on']) assert.ok(marketV2En[`mv.w.draft.${when}`], when);
});

test('taking a deal opens its confirm step, with where it was shown', () => {
  assert.equal(takeHref('kurti', null), '/studio/deals/kurti?take=1');
  assert.equal(takeHref('kurti', { surface: 'matches', request_id: 'r1', position: 2 }), '/studio/deals/kurti?s=matches&rid=r1&pos=2&take=1');
  const cards = read('components/market-v2/DealCards.tsx');
  assert.match(cards, /meGate\(me, creatorActs\(me\)\)/);
  assert.doesNotMatch(cards, /listings\/\$\{[^}]+\}\/take/, 'a card never takes a deal by itself');
});

test('the deal beside a shop is the one that pays most', () => {
  assert.equal(mv.bestDeal(undefined), null);
  assert.equal(mv.bestDeal([{ id: 'a', per_delivered_paisa: null }, { id: 'b', per_delivered_paisa: 900 }, { id: 'c', per_delivered_paisa: 1200 }]).id, 'c');
});

test('a shop page and a creator home say no sums or names of others (D2, D7)', () => {
  const shop = read('components/market-v2/ShopProfile.tsx');
  assert.doesNotMatch(shop, /paid_paisa|top_earner|median_minutes/);
  // The coming payment steps are not drawn (D4).
  assert.doesNotMatch(shop + JSON.stringify(marketV2En), /with 10%|80%/);
  const home = read('components/market-v2/StudioHome.tsx');
  assert.match(home, /data\.shops !== null/);
  assert.match(home, /data\.leaderboard\?\.month === month/);
});

test('Creator Home reads few things before the first scroll (D13), links only when there are any', () => {
  const page = read('app/(app)/(studio)/studio/page.tsx');
  const home = page.slice(page.indexOf('function CreatorHome()'), page.indexOf('/** A block on its way'));
  const paths = [...home.matchAll(/useApi<[^(]+\('([^']+)'/g)].map((m) => m[1]);
  assert.deepEqual(paths, ['/market/creator/profile', '/market/today', '/market/creator/counts']);
  assert.match(home, /counts\.data\?\.contracts \? '\/market\/contracts' : null/);
  assert.match(home, /useNetworkAccess\(\)/);
  for (const block of ['MoneyPanel', 'ShareAndEarn', 'LevelPanel', 'ProfileViews']) assert.match(home, new RegExp(`near\\(<${block} />\\)`), block);
});

test('staff decide a Today card on the moderation page', () => {
  const page = read('app/admin/moderation/page.tsx');
  assert.match(page, /useAdminData<[^(]+\('\/market\/today'\)/);
  assert.match(page, /\/market\/today\/\$\{row\.id\}\/decide/);
});

test('Message opens the chat with that creator, a new one about a live listing', () => {
  const actions = read('components/market-v2/actions.tsx');
  assert.match(actions, /threads\.find\(\(thread\) => thread\.counterpart\.handle === creator\.handle\)/);
  assert.match(actions, /'\/market\/threads', \{ listing_id: listingId, creator_handle: creator\.handle \}/);
  assert.match(actions, /router\.push\(`\/creators\/inbox\?thread=\$\{id\}`\)/);
  // The chats read `?thread=` only: a link with the creator in it opens an empty page.
  for (const file of ['market-v2/HirePanel.tsx', 'market-v2/SellerHome.tsx', 'market/SellerFeed.tsx']) {
    const source = read(`components/${file}`);
    assert.doesNotMatch(source, /inbox\?creator=/, file);
    assert.match(source, /<MessageButton/, file);
  }
});

test('menus are solid: glass inside the glass top bar has nothing to blur', () => {
  const css = read('app/globals.css');
  assert.match(css, /\n\.popover \{[^}]*background: var\(--surface\);/);
  const others = [...css.matchAll(/([^{}]*\.popover\b[^{}]*)\{([^}]*)\}/g)].filter(([, , body]) => /backdrop-filter|--glass-fill/.test(body));
  assert.deepEqual(others.map(([, selector]) => selector.trim()), []);
});

test('a creator or shop page that is not there says so, not that no deal matches', () => {
  const shells = read('app/(network)/shells.tsx');
  const part = (from, to) => shells.slice(shells.indexOf(`function ${from}`), shells.indexOf(`function ${to}`));
  for (const [page, key] of [[part('StorefrontShell', 'ShopShell'), 'creatorGone'], [part('ShopShell', 'OrderShell'), 'shopGone']]) {
    // One that only ever says "loading" needs no text: the media kit opens on the app.
    const lines = [...page.matchAll(/<Status [^\n]*?\/>/g)].map((m) => m[0]).filter((line) => !line.startsWith("<Status load={{ state: 'loading' }}"));
    assert.equal(lines.length, 2, key);
    for (const line of lines) assert.ok(line.includes(`gone={c.${key}}`), line);
  }
});
