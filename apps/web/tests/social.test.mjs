import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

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
