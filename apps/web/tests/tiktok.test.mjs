import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

import { embedUrl } from '../lib/channel.ts';
import { fill } from '../lib/network.ts';
import * as tiktok from '../lib/tiktok.ts';

const {
  given, lengthLine, linkPlatform, percentOf, playerUrl, plot, safeUrl, signed, tiktokBn, tiktokEn, tiktokProblem, viewsLabel, whenLine,
} = tiktok;
const real = createRequire(import.meta.url);
const ts = real('typescript');
const { createElement } = real('react');
const { renderToStaticMarkup } = real('react-dom/server');
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const words = { en: tiktokEn, bn: tiktokBn };

/** A component of the app with its imports replaced; class names come back as written. */
function load(file, stubs) {
  const { outputText } = ts.transpileModule(src(file), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  });
  const out = {};
  const css = { __esModule: true, default: new Proxy({}, { get: (_, key) => String(key) }) };
  new Function('require', 'exports', outputText)((name) => stubs[name] ?? (name.endsWith('.css') ? css : real(name)), out);
  return out;
}

const session = (locale) => ({
  useSession: () => ({ locale, t: (key, params = {}) => fill(words[locale][key] ?? key, params) }),
});
const box = (tag) => ({ children, title, label, value }) => createElement(tag, null, title, label, value, children);
const ui = {
  Card: box('section'), Chip: box('em'), Drawer: box('aside'), EmptyState: box('p'), LoadingBlock: () => createElement('p', null, 'loading'),
  ErrorState: ({ error }) => createElement('p', null, `error:${error.message}`), Row: box('div'),
};
const base = (locale) => ({ '@/components/ui': ui, '@/lib/api': { api: {} }, '@/lib/session': session(locale), '@/lib/tiktok': tiktok });
const cover = (locale) => load('components/tiktok/Cover.tsx', base(locale));

test('the two languages say the same things', () => {
  assert.deepEqual(Object.keys(tiktokBn), Object.keys(tiktokEn));
  for (const key of Object.keys(tiktokEn)) {
    const holes = (text) => (text.match(/\{\w+\}/g) ?? []).sort();
    assert.deepEqual(holes(tiktokBn[key]), holes(tiktokEn[key]), key);
    assert.ok(tiktokBn[key].trim() && !tiktokBn[key].includes('—'), key);
  }
});

test('a number TikTok did not give is a dash, never a zero', () => {
  assert.equal(given(null, 'en'), '—');
  assert.equal(given(undefined, 'en'), '—');
  assert.equal(given(0, 'en'), '0');
  assert.equal(given(12345, 'en'), '12,345');
  assert.equal(given(12345, 'bn'), '১২,৩৪৫');
  assert.equal(signed(null, 'en'), '—');
  assert.equal(signed(40, 'en'), '+40');
  assert.equal(signed(0, 'en'), '0');
  assert.equal(signed(-3, 'en'), '-3');
  assert.equal(percentOf(null, 'en'), '—');
  assert.equal(percentOf(1234, 'en'), '12.34%');
  assert.equal(whenLine(null, 'en'), '—');
  assert.match(whenLine('2026-12-29T09:05:00Z', 'en'), /29 Dec.*3:05/);
});

test('TikTok views are never called verified', () => {
  assert.equal(viewsLabel('tiktok', 'L2'), 'tt.views');
  assert.equal(viewsLabel('tiktok', 'T2'), 'tt.testViews');
  assert.equal(viewsLabel('youtube', 'L1'), 'hire.pf.views');
  // The manifests of Facebook and Instagram say verified_views: false.
  for (const platform of ['facebook_page', 'instagram']) assert.equal(viewsLabel(platform, 'L2'), 'tt.views');
});

test('lengths, links and the player', () => {
  assert.equal(lengthLine(21), '0:21');
  assert.equal(lengthLine(3725), '1:02:05');
  assert.equal(lengthLine(null), null);
  assert.equal(lengthLine(0), null); // a photo post
  for (const link of ['https://www.tiktok.com/@a/video/7300000000000000001', 'vm.tiktok.com/ZMabc/', 'HTTPS://VT.TIKTOK.COM/x', 'm.tiktok.com/v/1'])
    assert.equal(linkPlatform(link), 'tiktok', link);
  for (const link of ['https://youtu.be/dQw4w9WgXcQ', 'https://tiktok.com.evil.test/x', 'https://evil.test/tiktok.com', '', 'http://%'])
    assert.equal(linkPlatform(link), 'youtube', link);
  assert.equal(linkPlatform('https://www.instagram.com/reel/C1aBcDeFgHi/'), 'instagram');
  assert.equal(linkPlatform('m.facebook.com/watch/?v=12'), 'facebook_page');
  for (const link of ['https://instagram.com.evil.test/reel/x', 'https://notfacebook.com/x']) assert.equal(linkPlatform(link), 'youtube', link);
  assert.equal(playerUrl('7300000000000000001'), 'https://www.tiktok.com/player/v1/7300000000000000001?rel=0');
  for (const wrong of [null, '', 'abc', '123"><script>']) assert.equal(playerUrl(wrong), null);
  assert.equal(embedUrl({ platform: 'tiktok', content_id: '7300000000000000001', url: 'x' }), 'https://www.tiktok.com/player/v1/7300000000000000001?rel=0');
  assert.equal(embedUrl({ platform: 'youtube', content_id: 'dQw4w9WgXcQ', url: 'x' }), 'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ');
  assert.equal(safeUrl('javascript:alert(1)'), null);
  assert.equal(safeUrl('http://a.test'), null);
  assert.equal(safeUrl('https://a.test/x'), 'https://a.test/x');
});

test('a refusal with a next step has its own words', () => {
  assert.equal(tiktokProblem({ details: { reason: 'SOCIAL_SCOPE_MISSING' } }), 'tt.err.scope');
  assert.equal(tiktokProblem({ details: { reason: 'SOCIAL_TOKEN_EXPIRED' } }), 'tt.err.again');
  assert.equal(tiktokProblem({ details: null }), null);
  assert.equal(tiktokProblem(new Error('x')), null);
});

const reading = (hour, views) => ({ read_at: `2026-12-29T${String(hour).padStart(2, '0')}:00:00Z`, views, likes: 5, comments: null, shares: 1 });

test('the line goes up with the views, and an unknown count is no point', () => {
  const { points, low, high } = plot([reading(1, 100), reading(2, null), reading(3, 150), reading(5, 300)], 400, 100);
  assert.deepEqual([low, high, points.length], [100, 300, 3]);
  assert.deepEqual([points[0].x, points[0].y, points[2].x, points[2].y], [0, 100, 400, 0]);
  assert.equal(points[1].x, 200);
  assert.deepEqual(plot([], 400, 100).points, []);
  assert.equal(plot([reading(1, 7), reading(2, 7)], 400, 100).points[0].y, 50);
});

const perf = (over = {}) => ({
  video: { content_id: '7300000000000000001', url: 'https://www.tiktok.com/@a/video/7300000000000000001', title: 'Unboxing', published_at: '2026-12-28T09:00:00Z', duration_seconds: 21, cover_url: null, available: true },
  tiktok: { read_at: '2026-12-29T03:00:00Z', views: 300, likes: 5, comments: null, shares: 1, sandbox: false },
  derived: { engagement_bps: null, views_since_previous: 150, previous_read_at: '2026-12-29T01:00:00Z', views_24h: null, views_7d: null },
  series: [reading(1, 150), reading(3, 300)],
  health: { status: 'FRESH', followed: true, every_minutes: 10, next_read_at: null },
  ...over,
});
function panel(data, locale = 'en', props = {}) {
  const parts = { ...base(locale), '@/lib/network': { money: (paisa) => `Tk${paisa / 100}` }, '@/lib/useApi': { useApi: () => ({ data, error: null, reload: () => undefined }) }, './Cover': cover(locale) };
  parts['./ViewsChart'] = load('components/tiktok/ViewsChart.tsx', base(locale));
  return renderToStaticMarkup(createElement(load('components/tiktok/PerformancePanel.tsx', parts).PerformancePanel, { path: '/x', ...props }));
}

test('the panel keeps TikTok numbers, our sums and the shop’s orders apart', () => {
  for (const locale of ['en', 'bn']) {
    const say = words[locale];
    const html = panel(perf(), locale);
    for (const key of ['tt.perf.views', 'tt.perf.derived', 'tt.perf.chart', 'tt.perf.open', 'tt.perf.table']) assert.ok(html.includes(say[key]), key);
    assert.ok(html.includes(fill(say['tt.perf.from'], { time: whenLine('2026-12-29T03:00:00Z', locale) })));
    assert.ok(html.includes('<dd>—</dd>'), 'comments were not given');
    assert.ok(!html.includes(say['tt.sales.title']) && !html.includes(say['tt.sandbox']) && !html.includes('<iframe'));
  }
  const sales = { clicks: 9, clicks_human: 8, orders: 2, orders_confirmed: 1, conversion_bps: 2500, revenue_paisa: 90000, commission_paisa: 9000, spent_paisa: 0, committed_paisa: 50000, roi_bps: 18000 };
  const shop = panel(perf({ sales }));
  assert.ok(shop.indexOf(tiktokEn['tt.sales.title']) > shop.indexOf(tiktokEn['tt.perf.table']));
  assert.ok(shop.includes('Tk900') && shop.includes('25%') && shop.includes('180%') && shop.includes(tiktokEn['tt.sales.note']));
});

test('the shop of a hire gets its own orders and the reason, not one TikTok number', () => {
  const sales = { clicks: 9, clicks_human: 8, orders: 2, orders_confirmed: 1, conversion_bps: 2500, revenue_paisa: 90000, commission_paisa: 9000, spent_paisa: 0, committed_paisa: 50000, roi_bps: 18000 };
  const kept = perf({ tiktok: null, series: [], checked_at: '2026-12-29T04:00:00Z', withheld: 'TIKTOK_APP_APPROVAL_REQUIRED', sales, health: { status: 'WAITING', followed: false, every_minutes: null, next_read_at: null } });
  for (const locale of ['en', 'bn']) {
    const say = words[locale];
    const html = panel(kept, locale, { refreshPath: '/r' });
    for (const key of ['tt.perf.withheld', 'tt.perf.open', 'tt.sales.title']) assert.ok(html.includes(say[key]), key);
    // Its link, and when we last saw the post up: ours to tell.
    assert.ok(html.includes(fill(say['tt.perf.up'], { time: whenLine('2026-12-29T04:00:00Z', locale) })));
    for (const key of ['tt.perf.none', 'tt.perf.derived']) assert.ok(!html.includes(say[key]), key);
    assert.ok(!html.includes(`>${say['tt.refresh']}<`) && !html.includes('<dd>'));
  }
});

test('old, hidden and test readings say so', () => {
  const health = (status) => ({ status, followed: false, every_minutes: null, next_read_at: null });
  const time = whenLine('2026-12-29T03:00:00Z', 'en');
  for (const status of ['STALE', 'UNAVAILABLE', 'DISCONNECTED']) {
    const html = panel(perf({ health: health(status) }), 'en', { refreshPath: '/r' });
    assert.ok(html.includes(fill(tiktokEn[`tt.health.${status}`], { time })), status);
    assert.ok(html.includes('<dd>300</dd>'), 'the last good number stays');
    assert.equal(html.includes(`>${tiktokEn['tt.refresh']}<`), status !== 'DISCONNECTED');
  }
  const test = panel(perf({ tiktok: { ...perf().tiktok, sandbox: true }, money_held: 'SANDBOX' }));
  assert.ok(test.includes(tiktokEn['tt.sandbox']) && test.includes(tiktokEn['tt.held.SANDBOX']));
  assert.ok(panel(perf({ money_held: 'TIKTOK_APP_APPROVAL_REQUIRED' })).includes(tiktokEn['tt.held.TIKTOK_APP_APPROVAL_REQUIRED']));
  const none = panel(perf({ tiktok: null, series: [], health: health('WAITING') }));
  assert.ok(none.includes(tiktokEn['tt.perf.none']) && !none.includes('<dd>'));
});

const SCOPES = ['user.info.basic', 'user.info.profile', 'user.info.stats', 'video.list'];
const account = (over = {}) => ({
  id: 'c1', status: 'LIVE', sandbox: false, scopes: SCOPES, missing_scopes: [], last_synced_at: '2026-12-29T03:00:00Z', last_error: null, connected_at: '2026-12-29T02:00:00Z',
  profile: { channel_row_id: 'r1', display_name: 'Rima', username: 'rima', avatar_url: null, bio: 'Books', is_verified: true, followers: 1200, following: 3, likes_total: null, video_count: 14, profile_url: 'https://www.tiktok.com/@rima', read_at: '2026-12-29T03:00:00Z' },
  ...over,
});
function card(one, locale = 'en', canConnect = true) {
  const parts = { ...base(locale), './VideoPicker': { VideoPicker: () => null } };
  return renderToStaticMarkup(createElement(load('components/tiktok/TikTokCard.tsx', parts).TikTokAccountCard, {
    account: one, canConnect, onConnect: () => undefined, onChanged: () => undefined,
  }));
}

test('a connected account shows only what TikTok gave', () => {
  const html = card(account());
  for (const text of ['Rima', '@rima', 'Books', '1,200', '14', tiktokEn['tt.verified'], tiktokEn['tt.live'], tiktokEn['tt.choose'], tiktokEn['tt.refresh'], tiktokEn['tt.disconnect']])
    assert.ok(html.includes(text), text);
  // Another account is added on the accounts card, the same way as for the other platforms.
  assert.match(src('components/social/ConnectAccounts.tsx'), /sc\.another/);
  assert.ok(html.includes('<dd>—</dd>') && !html.includes(tiktokEn['tt.reconnect']) && !html.includes(tiktokEn['tt.sandboxNote']));
  const partial = card(account({ sandbox: true, missing_scopes: ['video.list'] }));
  assert.ok(partial.includes(tiktokEn['tt.missing']) && partial.includes(tiktokEn['tt.reconnect']) && partial.includes(tiktokEn['tt.sandboxNote']));
  assert.ok(!partial.includes(tiktokEn['tt.choose']));
  const expired = card(account({ status: 'EXPIRED' }));
  assert.ok(expired.includes(tiktokEn['tt.expiredNote']) && expired.includes(tiktokEn['tt.reconnect']) && !expired.includes(`>${tiktokEn['tt.refresh']}<`));
  assert.ok(expired.includes(`>${tiktokEn['tt.reconnect']}</button>`) && !card(account({ status: 'EXPIRED' }), 'en', false).includes(`>${tiktokEn['tt.reconnect']}</button>`));
});

test('the account and its videos each say when they were read, and neither says live', () => {
  const at = { account: '2026-12-29T01:00:00Z', videos: '2026-12-29T03:00:00Z', connection: '2026-12-29T05:00:00Z' };
  const one = account({ last_synced_at: at.connection, videos: { count: 2, read_at: at.videos } });
  one.profile = { ...one.profile, read_at: at.account };
  for (const locale of ['en', 'bn']) {
    const say = words[locale];
    const html = card(one, locale);
    assert.ok(html.includes(fill(say['tt.synced'], { time: whenLine(at.account, locale) })));
    assert.ok(html.includes(fill(say['tt.chosenRead'], { time: whenLine(at.videos, locale) })) && html.includes(say['tt.chosenHow']));
    // A reading of a video moves the connection's time; it says nothing about the followers.
    assert.ok(!html.includes(whenLine(at.connection, locale)));
  }
  assert.ok(card({ ...one, videos: { count: 0, read_at: null } }).includes(tiktokEn['tt.chosenNone']));
  for (const text of Object.values(tiktokEn)) assert.ok(!/real.?time|instant/i.test(text), text);
});

test('the page finishes a connection with one POST and takes the ticket out of the address', () => {
  const page = src('app/(app)/(studio)/studio/channels/page.tsx');
  assert.match(page, /usedTickets\.has\(ticket\)/);
  assert.match(page, /api\.post<FinishAnswer>\('\/social\/connections\/finish', \{ ticket \}\)/);
  assert.match(page, /replaceState\(null, '', `\$\{window\.location\.pathname\}\?social=/);
  assert.match(page, /platform: linkPlatform\(link\)/);
});

test('on a phone the portfolio is a list of blocks, not a table wider than the screen', () => {
  assert.match(src('app/(app)/(studio)/studio/channels/page.tsx'), /className=\{`table \$\{styles\.works\}`\}/);
  const css = src('components/tiktok/tiktok.module.css');
  assert.match(css, /table\.works \{ white-space: normal;/);
  assert.match(css, /@media \(max-width: 1100px\) \{\s+table\.works, table\.works tbody, table\.works tr, table\.works td \{ display: block; \}/);
});

test('the legal pages say what is read, who sees it, and how to end it, in both languages', () => {
  const [policy, terms, deletion] = ['privacy-policy', 'terms', 'account-deletion'].map((page) => src(`app/${page}/content.ts`));
  for (const text of ['followers, accounts followed, likes and videos', 'never the video file', 'We then give up our access at TikTok', 'ফলোয়ার, ফলোয়িং, লাইক ও ভিডিওর সংখ্যা',
    // What is easy to leave out: we read again by ourselves, others see a part, the player loads with the page.
    'again by ourselves', 'আমরা নিজে থেকেই', 'Other people can see a part of it', 'অন্যরাও দেখতে পারেন', 'even before a video is played', 'ভিডিও চালানোর আগেই'])
    assert.ok(policy.includes(text), text);
  assert.ok(terms.includes('ecomsbd is not run or endorsed by TikTok') && terms.includes('ecomsbd TikTok-এর পরিচালিত বা অনুমোদিত সেবা নয়'));
  assert.equal(deletion.match(/TikTok-এ ecomsbd-এর অনুমতি|access at TikTok is given up/g).length, 2);
  // No page may claim an approval that TikTok has not given.
  assert.doesNotMatch(policy + terms + deletion, /approved by TikTok|TikTok partner/i);
});

test('no page claims an approval that TikTok has not given', () => {
  const pages = ['privacy-policy', 'terms', 'account-deletion'].map((page) => src(`app/${page}/content.ts`)).join('');
  assert.doesNotMatch(pages + src('lib/tiktok.ts'), /approved by TikTok|TikTok partner/i);
});
