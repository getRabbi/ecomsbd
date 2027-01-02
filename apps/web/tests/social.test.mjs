import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

import { policySections } from '../app/privacy-policy/content.ts';
import { fill } from '../lib/network.ts';
import * as social from '../lib/social.ts';
import * as tiktok from '../lib/tiktok.ts';

/** Connecting an account on any platform by signing in there: the card on three screens. */

const { accountNumbers, atName, loginResult, plainNumber, socialBn, socialEn } = social;
const real = createRequire(import.meta.url);
const ts = real('typescript');
const { createElement } = real('react');
const { renderToStaticMarkup } = real('react-dom/server');
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const words = { en: socialEn, bn: socialBn };

function load(file, stubs) {
  const { outputText } = ts.transpileModule(src(file), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  });
  const out = {};
  const css = { __esModule: true, default: new Proxy({}, { get: (_, key) => String(key) }) };
  new Function('require', 'exports', outputText)((name) => stubs[name] ?? (name.endsWith('.css') ? css : real(name)), out);
  return out;
}

const box = (tag) => ({ children, title, label }) => createElement(tag, null, title, label, children);
function card(data, props = {}, locale = 'en') {
  const state = { data, error: null, loading: false, refreshing: false, reload: () => undefined };
  const parts = {
    '@/components/ui': { Card: box('section'), Chip: box('em'), LoadingBlock: () => createElement('p', null, 'loading'), ErrorState: ({ error }) => createElement('p', null, `error:${error.message}`) },
    '@/components/market-v2/icons': { PlatformMark: ({ code }) => createElement('i', null, `mark:${code}`) },
    'next/link': { __esModule: true, default: ({ href, children }) => createElement('a', { href }, children) },
    '@/lib/api': { api: {} },
    '@/lib/session': { useSession: () => ({ locale, t: (key, params = {}) => fill(words[locale][key] ?? key, params) }) },
    '@/lib/social': social, '@/lib/tiktok': tiktok, '@/lib/useApi': { useApi: () => state },
  };
  return renderToStaticMarkup(createElement(load('components/social/ConnectAccounts.tsx', parts).ConnectAccounts, props));
}

const account = (over = {}) => ({
  id: 'a1', state: 'LIVE', name: 'Rima Styles', username: 'rimastyles', avatar_url: null, url: 'https://www.instagram.com/rimastyles/', followers: 8450, following: 310,
  likes_total: null, video_count: 230, view_count: null, is_verified: null, read_at: '2026-12-29T03:00:00Z', sandbox: false, missing_scopes: [], ...over,
});
const NAMES = { facebook_page: 'Facebook Page', youtube: 'YouTube', instagram: 'Instagram', tiktok: 'TikTok' };
const platforms = (over = {}) => ({
  platforms: Object.entries(NAMES).map(([code, name]) => ({ code, name, connect: 'login', accounts: [], ...over[code] })),
});
const buttons = (html, text) => html.split(`>${text}</button>`).length - 1;

test('the two languages say the same things', () => {
  assert.deepEqual(Object.keys(socialBn), Object.keys(socialEn));
  for (const key of Object.keys(socialEn)) {
    const holes = (text) => (text.match(/\{\w+\}/g) ?? []).sort();
    assert.deepEqual(holes(socialBn[key]), holes(socialEn[key]), key);
    assert.match(socialBn[key], /[ঀ-৿]/, key);
  }
  // Numbers come about once an hour: nothing here promises live or instant ones.
  for (const text of Object.values(socialEn)) assert.ok(!/real.?time|instant/i.test(text), text);
});

test('every platform has its own Connect button, and says what is read before it is pressed', () => {
  for (const locale of ['en', 'bn']) {
    const say = words[locale];
    const html = card(platforms(), {}, locale);
    assert.equal(buttons(html, say['sc.connect']), 4);
    for (const [code, name] of Object.entries(NAMES)) {
      assert.ok(html.includes(`aria-label="${fill(say['sc.connectName'], { name })}"`), code);
      assert.ok(html.includes(say[`sc.what.${code}`]), code);
    }
    assert.ok(html.includes(say['sc.never']) && html.includes('href="https://ecomsbd.com/privacy-policy"'));
  }
});

test('a platform that is not open has no button and says why', () => {
  const html = card(platforms({ instagram: { connect: null }, youtube: { connect: 'code' } }), { manage: true });
  assert.equal(buttons(html, socialEn['sc.connect']), 2);
  assert.ok(html.includes(socialEn['sc.soon']) && html.includes(fill(socialEn['sc.soonNote'], { name: 'Instagram' })));
  assert.ok(html.includes(socialEn['sc.byCode']) && !html.includes(fill(socialEn['sc.soonNote'], { name: 'YouTube' })));
});

test('a connected account shows only what the platform gave, and when', () => {
  const data = platforms({ instagram: { accounts: [account()] }, tiktok: { accounts: [account({ id: 't1', name: 'Rima on TikTok' })] } });
  const manage = card(data, { manage: true });
  for (const text of ['Rima Styles', '@rimastyles', '8,450', '310', '230', socialEn['sc.posts'], tiktok.whenLine('2026-12-29T03:00:00Z', 'en')]) assert.ok(manage.includes(text), text);
  assert.ok(!manage.includes(`<dt>${socialEn['sc.likes']}</dt>`), 'no total likes on Instagram: left out, not 0');
  // An account stands once: the page's fuller card for it takes its place.
  const own = card(data, { manage: true, instead: { t1: createElement('b', null, 'the fuller card') } });
  assert.ok(own.includes('the fuller card') && !own.includes('Rima on TikTok') && own.includes('Rima Styles'));
  // Without that card TikTok is only shown: its controls are in it.
  assert.equal(buttons(manage, socialEn['sc.refresh']), 1);
  assert.equal(buttons(manage, socialEn['sc.disconnect']), 1);
  const elsewhere = card(data);
  assert.equal(buttons(elsewhere, socialEn['sc.refresh']) + buttons(elsewhere, socialEn['sc.disconnect']), 0);
  assert.ok(elsewhere.includes('href="/studio/channels"'));
});

test('an ended login keeps its last numbers and asks to connect again', () => {
  const html = card(platforms({ facebook_page: { accounts: [account({ state: 'EXPIRED' })] } }), { manage: true });
  assert.ok(html.includes('8,450') && html.includes(fill(socialEn['sc.expiredNote'], { name: 'Facebook Page' })));
  assert.equal(buttons(html, socialEn['sc.expired']), 1);
  assert.equal(buttons(html, socialEn['sc.refresh']), 0);
  const partial = card(platforms({ instagram: { accounts: [account({ missing_scopes: ['instagram_business_manage_insights'] })] } }), { manage: true });
  assert.ok(partial.includes(socialEn['sc.missing']) && buttons(partial, socialEn['sc.expired']) === 1);
});

/** A page one can press buttons on: state is kept between renders, effects do not run. */
function press(file, stubs) {
  const memory = new Map();
  let at = '';
  let slot = 0;
  const react = {
    ...real('react'), useEffect: () => undefined, useRef: (current) => ({ current }),
    useState: (first) => {
      const key = `${at}#${slot++}`;
      if (!memory.has(key)) memory.set(key, typeof first === 'function' ? first() : first);
      return [memory.get(key), (next) => memory.set(key, typeof next === 'function' ? next(memory.get(key)) : next)];
    },
  };
  const all = { react, ...stubs };
  for (const [name, path] of Object.entries({ '@/components/social/ConnectAccounts': 'components/social/ConnectAccounts.tsx', '@/components/tiktok/TikTokCard': 'components/tiktok/TikTokCard.tsx' })) all[name] = load(path, all);
  const Page = load(file, all).default;
  const text = (node) => (Array.isArray(node) ? node.map(text).join('') : node?.props ? text(node.props.children) : typeof node === 'string' ? node : '');
  function walk(node, path, found) {
    if (Array.isArray(node)) node.forEach((child, n) => walk(child, `${path}.${child?.key ?? n}`, found));
    else if (typeof node === 'string') found.words.push(node);
    else if (typeof node?.type === 'function') {
      [at, slot] = [path, 0];
      walk(node.type(node.props), `${path}/`, found);
    } else if (node?.props) {
      if (node.type === 'button') found.buttons.push(node);
      walk(node.props.children, `${path}>`, found);
    }
    return found;
  }
  const show = () => walk(createElement(Page), '', { words: [], buttons: [] });
  return {
    words: () => show().words,
    click: async (label) => {
      show().buttons.find((button) => text(button) === label).props.onClick();
      await new Promise((done) => setTimeout(done));
    },
  };
}

function channels({ search, data, tiktokData = null, api }) {
  const place = { search, pathname: '/studio/channels' };
  globalThis.window = { location: place, history: { replaceState: (_state, _title, url) => { place.search = url.split('?')[1] ?? ''; } } };
  const reads = [];
  const answers = { '/social/accounts': data, '/social/tiktok': tiktokData };
  const plain = ({ children }) => children ?? null;
  const say = { ...tiktok.tiktokEn, ...socialEn };
  const page = press('app/(app)/(studio)/studio/channels/page.tsx', {
    '@/components/ui': { Card: plain, Chip: () => null, Drawer: plain, EmptyState: () => null, LoadingBlock: () => null, ErrorState: () => 'an error' },
    '@/components/shell': { PageHeader: () => null }, '@/components/tiktok/PerformancePanel': {}, './VideoPicker': {},
    '@/components/market-v2/icons': { PlatformMark: () => null }, 'next/link': { __esModule: true, default: plain },
    'next/navigation': { useSearchParams: () => new URLSearchParams(place.search) },
    '@/lib/api': { api }, '@/lib/channel': { platformName: (code) => code }, '@/lib/social': social, '@/lib/tiktok': tiktok,
    '@/lib/session': { useSession: () => ({ locale: 'en', t: (key, params = {}) => fill(say[key] ?? key, params) }) },
    '@/lib/useApi': { useApi: (path) => ({ data: answers[path] ?? null, error: null, loading: false, refreshing: false, reload: () => reads.push(path) }) },
  });
  return { page, place, reads };
}

test('"Connected" goes away when the account is disconnected', async () => {
  const gone = [];
  const api = { delete: async (path) => gone.push(path), post: async () => ({}) };
  const data = platforms({ youtube: { accounts: [account()] } });
  const { page, place, reads } = channels({ search: 'social=connected&on=youtube', data, api });
  await page.click(socialEn['sc.refresh']);
  assert.ok(page.words().includes(socialEn['sc.result.connected']), 'a refresh leaves it');
  await page.click(socialEn['sc.disconnect']);
  assert.ok(page.words().includes(socialEn['sc.result.connected']), 'asking first changes nothing');
  await page.click(socialEn['sc.yes']);
  assert.deepEqual(gone, ['/social/accounts/a1']);
  assert.ok(!page.words().includes(socialEn['sc.result.connected']));
  assert.equal(place.search, '', 'nor does it come back with a reload');
  assert.ok(reads.includes('/social/accounts'));
});

test('a disconnect that failed keeps the notice, and a failed refresh shows what was read', async () => {
  const api = { delete: async () => { throw new Error('down'); }, post: async () => { throw new Error('down'); } };
  const data = platforms({ youtube: { accounts: [account()] } });
  const { page, reads } = channels({ search: 'social=connected&on=youtube', data, api });
  await page.click(socialEn['sc.refresh']);
  assert.ok(page.words().includes('an error') && !page.words().includes(socialEn['sc.refreshed']));
  assert.ok(reads.includes('/social/accounts'), 'the numbers are read again');
  await page.click(socialEn['sc.disconnect']);
  await page.click(socialEn['sc.yes']);
  assert.ok(page.words().includes(socialEn['sc.result.connected']));
});

test('the same for TikTok, which has its own card', async () => {
  const mine = { id: 't1', status: 'LIVE', sandbox: false, missing_scopes: [], last_synced_at: null, profile: { channel_row_id: 't1', display_name: 'Rima' } };
  const { page } = channels({
    search: 'social=connected&on=tiktok', data: platforms({ tiktok: { accounts: [account({ id: 't1' })] } }), tiktokData: { available: true, sandbox: false, scopes: [], accounts: [mine] },
    api: { delete: async () => undefined },
  });
  assert.ok(page.words().includes(socialEn['sc.result.tiktok']));
  await page.click(tiktok.tiktokEn['tt.disconnect']);
  await page.click(tiktok.tiktokEn['tt.yes']);
  assert.ok(!page.words().includes(socialEn['sc.result.tiktok']));
});

test('the privacy policy says what is done with data from Google, in both languages', () => {
  const section = policySections.find((s) => s.id === 'integrations');
  const parts = ['en', 'bn'].map((locale) => section[locale].paragraphs);
  assert.equal(parts[0].length, parts[1].length);
  for (const paragraphs of parts) {
    const all = paragraphs.join(' ');
    for (const said of ['youtube.readonly', 'YouTube API Services', 'Limited Use', 'https://developers.google.com/terms/api-services-user-data-policy', 'https://policies.google.com/privacy', 'https://myaccount.google.com/permissions']) assert.ok(all.includes(said), said);
  }
  assert.match(parts[0].join(' '), /use and transfer to any other app of information received from Google APIs will adhere to the Google API Services User Data Policy \(\S+\), including the Limited Use requirements/);
});

test('names, numbers and results', () => {
  assert.deepEqual([atName('@rima'), atName('rima'), atName(''), atName(null)], ['@rima', '@rima', null, null]);
  assert.deepEqual(accountNumbers('youtube', account({ following: null, view_count: 0 })), [['sc.subscribers', 8450], ['sc.views', 0], ['sc.videos', 230]]);
  assert.equal(plainNumber(12345, 'bn'), '১২,৩৪৫');
  assert.equal(loginResult(null, null), null);
  assert.equal(loginResult('finish', 'youtube'), null);
  assert.equal(loginResult('<script>', 'youtube'), null);
  assert.deepEqual(loginResult('connected', 'youtube'), { key: 'sc.result.connected', good: true });
  assert.deepEqual(loginResult('connected', 'tiktok'), { key: 'sc.result.tiktok', good: true });
  assert.deepEqual(loginResult('nothing', 'instagram'), { key: 'sc.nothing.instagram', good: false });
  assert.deepEqual(loginResult('nothing', '__proto__'), { key: 'sc.result.failed', good: false });
  for (const outcome of ['declined', 'expired', 'failed', 'claimed']) assert.deepEqual(loginResult(outcome, 'youtube'), { key: `sc.result.${outcome}`, good: false });
});

test('the card is on Channels, and the profile leads there', () => {
  assert.match(src('app/(app)/(studio)/studio/channels/page.tsx'), /<ConnectAccounts accounts=\{accounts\} manage /);
  assert.match(src('components/studio/ProfileOverview.tsx'), /href="\/studio\/channels" aria-label/);
  // A creator who came from the first steps goes back to them.
  assert.match(src('app/(app)/(studio)/studio/channels/page.tsx'), /href="\/studio\/setup">\{t\('sc\.next'\)\}/);
});
