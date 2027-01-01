import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { before, test } from 'node:test';

import { KIND_COOKIE, kindCookie } from '../lib/kind-cookie.ts';
import { takeLang } from '../lib/lang-param.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { conservative } from '../lib/site-static.ts';
import { siteWords } from '../lib/site-words.ts';
import { bundle } from './helpers/site-render.mjs';

/** D4 to D8: the menu bar, the phone menu, the footer, the language and the logged-in button. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const BUILD = conservative(parseSiteConfig({ market: { public: true }, couriers: ['steadfast'] }));

let pages;
let withLive;
before(async () => {
  const site = await bundle(`
    import { createElement as h } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { SiteShell } from '@/components/site/SiteChrome';
    import { HomeBody } from '@/components/site/SiteHome';
    import { FeesBody } from '@/components/site/FeesPage';
    import { MEMBER_BOOT } from '@/components/site/Motion';
    const BODIES = { '/': HomeBody, '/fees': FeesBody };
    export { MEMBER_BOOT };
    export const draw = (path, locale, config) =>
      renderToStaticMarkup(h(SiteShell, { locale, config, path }, BODIES[path] ? h(BODIES[path], { locale, config }) : null));
  `);
  pages = (path, locale) => site.draw(path, locale, BUILD);
  withLive = site.MEMBER_BOOT;
});

const shape = (value) =>
  Array.isArray(value) ? value.map(shape) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).map((key) => [key, shape(value[key])])) : typeof value;

test('the menu says the same things in both languages', () => {
  assert.deepEqual(shape(siteWords.bn), shape(siteWords.en));
});

test('D4: two menus that open on a click, one at a time, and the plain links', () => {
  const html = pages('/', 'en');
  const bar = html.slice(html.indexOf('<header'), html.indexOf('</header>'));
  assert.equal((bar.match(/<details name="site-menu"/g) ?? []).length, 2);
  for (const words of ['For sellers', 'For creators', 'How it works', 'Fees', 'Log in', 'Start free', 'Which plan is cheapest?', 'Get verified']) assert.ok(bar.includes(words), words);
  const menu = read('components/site/interactive.tsx');
  // Escape closes it and gives the focus back to its button; a click outside or on a link closes it.
  assert.match(menu, /event\.key === 'Escape' && menu\?\.open\) \{\s*menu\.removeAttribute\('open'\);\s*menu\.querySelector\('summary'\)\?\.focus\(\);/);
  assert.match(menu, /!menu\.contains\(event\.target as Node\)\) menu\.removeAttribute\('open'\)/);
  assert.match(menu, /closest\('a'\)\) ref\.current\?\.removeAttribute\('open'\)/);
});

test('D5: no link to the deals or the directory until there is something there', () => {
  for (const path of ['/', '/fees', '/sell']) {
    for (const locale of ['en', 'bn']) {
      assert.doesNotMatch(pages(path, locale).replace(/<main.*<\/main>/s, ''), /href="[^"]*\/(deals|explore)"/, `${locale} ${path}`);
    }
  }
  assert.match(read('components/site/live.tsx'), /useLiveConfig\(\)\?\.market\.open_deals \? /);
  const open = (market, counts = {}) => parseSiteConfig({ market, counts }).market.open_deals;
  assert.equal(open({ public: true, open_deals: true }), true);
  assert.equal(open({ public: true, open_deals: false }), false);
  // An older API counts them, from five on.
  assert.equal(open({ public: true }, { live_deals: 7 }), true);
  assert.equal(open({ public: false, open_deals: true }), false);
});

test('D6: the bar is solid white, with no blur and nothing that changes it', () => {
  const css = read('components/site/frame.module.css');
  assert.match(css, /\.bar \{[^}]*background: #fff;/);
  for (const file of ['components/site/frame.module.css', 'components/site/site.module.css', 'components/site/Motion.tsx']) {
    assert.doesNotMatch(read(file), /backdrop-filter|data-over-dark/, file);
  }
});

test('D7: the cookie holds the kind and nothing else, and logout deletes it', () => {
  assert.equal(kindCookie('SELLER', 'app.ecomsbd.com'), 'eb_kind=seller; Path=/; Domain=.ecomsbd.com; Max-Age=2592000; Secure; SameSite=Lax');
  assert.equal(kindCookie('CREATOR', 'app.ecomsbd.com'), 'eb_kind=creator; Path=/; Domain=.ecomsbd.com; Max-Age=2592000; Secure; SameSite=Lax');
  assert.equal(kindCookie(null, 'app.ecomsbd.com'), 'eb_kind=; Path=/; Domain=.ecomsbd.com; Max-Age=0; Secure; SameSite=Lax');
  // A test address, and one that only looks like ours, keep it to themselves.
  for (const host of ['localhost', 'notecomsbd.com']) assert.doesNotMatch(kindCookie('SELLER', host), /Domain/, host);
  const session = read('lib/session.tsx');
  assert.match(session, /event === 'SIGNED_OUT'\) \{\s*rememberKindForSite\(null\)/);
  assert.match(read('lib/shop.tsx'), /rememberKindForSite\(shop \? workspaceKind\(shop\) : null\)/);
  assert.match(read('app/privacy-policy/content.ts'), /eb_kind[\s\S]*eb_kind/);
});

test('D7: the page reads the cookie before the first paint and shows one button', () => {
  const mark = (cookie) => {
    let member = null;
    const parentElement = { setAttribute: (_name, value) => (member = value) };
    new Function('document', withLive)({ cookie, currentScript: { parentElement } });
    return member;
  };
  assert.equal(mark(`a=1; ${KIND_COOKIE}=seller; b=2`), 'seller');
  assert.equal(mark(`${KIND_COOKIE}=creator`), 'creator');
  for (const other of ['', `${KIND_COOKIE}=admin`, `x${KIND_COOKIE}=seller`, `${KIND_COOKIE}=sellerx`]) assert.equal(mark(other), null, other);
  const html = pages('/', 'bn');
  assert.ok(html.indexOf('eb_kind') < html.indexOf('<header'), 'before the bar');
  const css = read('components/site/frame.module.css');
  assert.match(css, /\.memberSeller,\s*\.memberCreator,\s*:global\(\[data-site\]\[data-member\]\) \.guest \{\s*display: none;/);
});

test('D8: every link from the site to the app names the language of its page', () => {
  for (const path of ['/', '/fees', '/sell', '/terms']) {
    for (const locale of ['en', 'bn']) {
      const links = [...pages(path, locale).matchAll(/href="(https:\/\/app\.ecomsbd\.com[^"]*)"/g)].map((m) => m[1].replaceAll('&amp;', '&'));
      assert.ok(links.length >= 6, `${locale} ${path}: ${links.length}`);
      for (const link of links) assert.equal(new URL(link).searchParams.get('lang'), locale, link);
    }
  }
  // The pages drawn in the browser too, and no address of the app written by hand.
  for (const file of ['app/(network)/shells.tsx', 'app/(network)/views.tsx', 'app/(network)/deal-cards.tsx']) assert.match(read(file), /takeHref\(deal\.slug, locale\)/, file);
});

test('D8: the app takes the language once and leaves the rest of the address alone', () => {
  assert.deepEqual(takeLang('?lang=bn&as=seller&next=%2Fhome'), { lang: 'bn', search: '?as=seller&next=%2Fhome' });
  assert.deepEqual(takeLang('?lang=en'), { lang: 'en', search: '' });
  assert.deepEqual(takeLang('?lang=fr&mode=signup'), { lang: null, search: '?mode=signup' });
  assert.deepEqual(takeLang('?mode=signup'), { lang: null, search: '?mode=signup' });
  const session = read('lib/session.tsx');
  assert.match(session, /window\.history\.replaceState\(/);
  // At load, before the first draw: Google and Apple return to an address without it and find the kept choice.
  assert.match(session, /\nkeepLinkedLocale\(\);/);
});

test('"Start free" knows the reader on a page for one of them, and asks on the others', () => {
  const start = (path) => /href="([^"]*)"[^>]*>Start free</.exec(pages(path, 'en'))[1].replaceAll('&amp;', '&');
  assert.match(start('/sell'), /as=seller/);
  assert.match(start('/earn'), /as=creator/);
  assert.doesNotMatch(start('/'), /as=/);
  assert.doesNotMatch(start('/how-it-works'), /as=/);
});

test('the menu leads to parts that exist', () => {
  for (const [file, id] of [['components/site/LaptopFrame.tsx', 'business'], ['components/site/Stages.tsx', 'stages'], ['components/site/Stages.tsx', 'verified'], ['components/site/FeeNumbers.tsx', 'calculator']]) {
    assert.ok(read(file).includes(`id="${id}"`), id);
  }
});
