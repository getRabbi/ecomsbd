import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { percent } from '../lib/network.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { liveStatus, payoutText, percentText } from '../lib/site-live.ts';
import { buildSiteConfig, conservative, payoutMeta } from '../lib/site-static.ts';
import { keepLastWords } from '../lib/site-text.ts';
import { siteCopy } from '../lib/site-copy.ts';
import { APP_ORIGIN, flattenSegmentFiles, headersFile, redirectsFile, setBanglaLang } from '../scripts/site-build.mjs';
import worker from '../site-worker/index.ts';
import { workspaceRoutes } from '../workspace-routes.mjs';

/**
 * WP "Static public site": ecomsbd.com as static files on the `ecomsbd-site`
 * Worker. The HTML is conservative, the live parts follow site-config in the
 * browser, `_redirects` keeps every workspace path on the app origin, and the
 * Worker makes the same two signed calls the Next routes make.
 */

const WEB = new URL('..', import.meta.url);
const read = (path) => readFileSync(new URL(path, WEB), 'utf8');

const LIVE_CONFIG = {
  market: { public: true, creator_signup: 'OPEN' },
  hire: { enabled: true, campaigns: true, direct: true, swarm: true, cpm: true, explore: true },
  money: { escrow_live: true },
  disputes: true,
  verified_platforms: ['youtube'],
  pricing: {
    version: 1,
    seller_fee_bps: 1000,
    creator_fee_bps: 0,
    vat_bps: 1500,
    vat_included: true,
    benefits: { metered: false, sms_segments: 100, auto_calls: 10 },
    ad_bonus: { sms_per_1000: 50, calls_per_1000: 5, sms_cap: 1000, calls_cap: 100 },
    packs: {},
  },
  offers: [],
  counts: { live_deals: 48, creators: 126 },
  couriers: ['steadfast'],
};

test('the HTML claims nothing the API has not confirmed in the browser', () => {
  const live = parseSiteConfig(LIVE_CONFIG);
  assert.equal(live.status.commission, 'LIVE');
  const safe = conservative(live);
  assert.deepEqual(safe.market, { public: false, creator_signup: 'CLOSED' });
  assert.equal(safe.money.escrow_live, false);
  assert.deepEqual(safe.counts, { live_deals: null, creators: null });
  assert.ok(Object.values(safe.status).every((state) => state !== 'LIVE'));
  assert.equal(safe.status.commission, 'EARLY_ACCESS');
  assert.equal(safe.status.escrow, 'EARLY_ACCESS', 'a LIVE escrow shows as early access');
  assert.equal(safe.status.views_facebook, 'COMING_SOON', 'a COMING_SOON stays COMING_SOON');
  // Prices, offers and couriers are the build's.
  assert.deepEqual(safe.pricing, live.pricing);
  assert.equal(safe.pricing.seller_fee_bps, 1000);
  assert.deepEqual(safe.offers, live.offers);
  assert.deepEqual(safe.couriers, ['steadfast']);
  // The build reads the API's answer from SITE_BUILD_CONFIG; without one nothing is claimed.
  assert.deepEqual(buildSiteConfig(JSON.stringify(LIVE_CONFIG)), safe);
  assert.equal(buildSiteConfig('not json').pricing, null);
  assert.equal(buildSiteConfig(undefined).market.creator_signup, 'CLOSED');
});

test('the live parts read the same config the server would', () => {
  const live = parseSiteConfig(LIVE_CONFIG);
  assert.equal(liveStatus(live, 'paid_work', 'EARLY_ACCESS'), 'LIVE');
  assert.equal(liveStatus(live, 'views_facebook', 'EARLY_ACCESS'), live.status.views_facebook);
  assert.equal(liveStatus(live, 'unknown', 'COMING_SOON'), 'COMING_SOON');
  const off = parseSiteConfig({ ...LIVE_CONFIG, hire: { enabled: false } });
  assert.equal(liveStatus(off, 'paid_work', 'LIVE'), 'EARLY_ACCESS');
  for (let bps = 0; bps <= 10_000; bps += 5) {
    for (const locale of ['en', 'bn']) assert.equal(percentText(bps, locale), percent(bps, locale), `${bps} ${locale}`);
  }
});

test('the words about creators follow the withdrawal fee, in the build and in the browser', () => {
  const words = { free: 'All of {price}.', fee: '{price}, less {payout}.', values: { price: '৳500' } };
  assert.equal(payoutText({ ...words, bps: 0, locale: 'en' }), 'All of ৳500.');
  assert.equal(payoutText({ ...words, bps: 250, locale: 'en' }), '৳500, less 2.5%.');
  assert.equal(payoutText({ ...words, bps: 250, locale: 'bn' }), '৳500, less ২.৫%.');

  const config = (payout_fee_bps) => buildSiteConfig(JSON.stringify({ ...LIVE_CONFIG, pricing: { ...LIVE_CONFIG.pricing, payout_fee_bps } }));
  for (const [locale, rate] of [['en', '2.5%'], ['bn', '২.৫%']]) {
    const { payout, feesPage, earnPage } = siteCopy[locale];
    for (const [meta, fee] of [[feesPage.meta, payout.feesMeta], [earnPage.meta, payout.earnMeta]]) {
      // Without a fee, or with an API that does not know it: the page says what it said.
      for (const none of [undefined, 0]) assert.deepEqual(payoutMeta(meta, fee, locale, config(none)), meta);
      const told = payoutMeta(meta, fee, locale, config(250));
      assert.equal(told.title, meta.title);
      assert.ok(told.description.includes(rate) && told.description.length <= 160, `${locale}: ${told.description.length}`);
    }
    // Each sentence that is no longer true has its other one, with the live rate in it.
    for (const [key, text] of Object.entries(payout)) assert.ok(text.includes('{payout}'), `${locale} ${key}`);
  }
  // The live config decides in the browser, as for the fee numbers.
  assert.match(read('components/site/live.tsx'), /payoutText\(\{ \.\.\.words, bps: pricing \? pricing\.payout_fee_bps : words\.bps \}\)/);
  assert.match(read('components/site/FAQ.tsx'), /item\.live \?\? item\.a/);
});

test('the live update stays out of the network copy tables and keeps space for every variant', () => {
  const live = read('components/site/live.tsx');
  assert.match(live, /^'use client';/);
  assert.doesNotMatch(live, /@\/lib\/network'/);
  assert.match(live, /useSyncExternalStore\(/);
  const css = read('components/site/site.module.css');
  assert.match(css, /\.swap > \[data-off\] \{\s*visibility: hidden;/);
  for (const [file, pattern] of [
    ['components/site/StatusBadge.tsx', /if \(STATIC_SITE\)/],
    ['components/site/FeeTable.tsx', /STATIC_SITE \? <LiveFee/],
    ['components/site/RolePages.tsx', /\{STATIC_SITE \? <EarnRef \/> : null\}/],
  ]) {
    assert.match(read(file), pattern, file);
  }
});

test('_redirects keeps every workspace path on the app origin, query and all', () => {
  const file = redirectsFile();
  const rules = file.split('\n').filter((line) => line && !line.startsWith('#'));
  const routes = workspaceRoutes(new URL('.', WEB).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
  assert.ok(routes.includes('dashboard') && routes.includes('signup') && !routes.includes('admin'));
  for (const route of routes) {
    assert.ok(rules.includes(`/${route} ${APP_ORIGIN}/${route} 302`), route);
    assert.ok(rules.includes(`/${route}/* ${APP_ORIGIN}/${route}/:splat 302`), route);
  }
  // The public pages are files, never redirected.
  for (const path of ['/', '/bn', '/sell', '/earn', '/fees', '/how-it-works', '/explore', '/deals', '/terms', '/go']) {
    assert.ok(!rules.some((rule) => rule.split(' ')[0] === path), path);
  }
  const dynamic = rules.filter((rule) => /[*:]/.test(rule.split(' ')[0]));
  assert.ok(dynamic.length <= 100, `${dynamic.length} dynamic rules (limit 100)`);
  assert.ok(rules.length - dynamic.length <= 2000);
  // Exact paths before patterns; the media kit before the storefront shell.
  assert.equal(rules.findIndex((rule) => /[*:]/.test(rule.split(' ')[0])), rules.length - dynamic.length);
  const mediaKit = rules.indexOf(`/u/:handle/media-kit ${APP_ORIGIN}/u/:handle/media-kit 302`);
  assert.ok(mediaKit >= 0 && mediaKit < rules.indexOf('/u/:handle /shell/store 200'));
  // Cloudflare reads a placeholder only at the start of a path segment, and the edge ignores
  // a splat with more path after it (`/@*/media-kit` is sent on by the storefront shell).
  assert.ok(!rules.some((rule) => /[^/]:[a-z]|\*./.test(rule.split(' ')[0])), 'placeholders and splats the edge matches');
  assert.match(read('app/(network)/shells.tsx'), /rest === 'media-kit'/);
  assert.ok(rules.includes('/o/:slug /shell/order 200'));
  assert.ok(rules.includes('/ecomsbd / 200'));
  const headers = headersFile();
  for (const header of ['X-Frame-Options: DENY', 'X-Content-Type-Options: nosniff', 'Referrer-Policy: strict-origin-when-cross-origin']) {
    assert.ok(headers.includes(`/*\n`) && headers.includes(header), header);
  }
  // `_headers` matches the address asked for, so every address a shell answers says noindex.
  for (const path of ['/deals', '/deals/*', '/bn/deals/*', '/@*', '/bn/@*', '/o/*', '/u/*', '/shop/*', '/bn/shop/*', '/shell/*']) {
    assert.ok(headers.includes(`${path}\n  X-Robots-Tag: noindex, nofollow`), path);
  }
});

test('the site Worker runs only for /go and the order post, so pages cost no CPU', () => {
  const config = read('wrangler.site.jsonc');
  assert.match(config, /"run_worker_first": \["\/go\/\*", "\/o\/\*\/order"\]/);
  assert.match(config, /"main": "site-worker\/index\.ts"/);
  assert.match(config, /"workers_dev": false/);
  assert.doesNotMatch(read('site-worker/index.ts'), /from 'next/);
});

const KEY = 'k'.repeat(40);
const ENV = { API_BASE_URL: 'https://api.test/v1', MARKET_LINK_HMAC_KEY: KEY, ASSETS: { fetch: async () => new Response('asset') } };

function signed(header, message) {
  const [, t, v1] = /^t=(\d+),v1=([0-9a-f]{64})$/.exec(header) ?? [];
  return v1 === createHmac('sha256', KEY).update(`${t}.${message}`).digest('hex');
}

async function withFetch(answer, run) {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return answer(String(url), init);
  };
  try {
    return { result: await run(), calls };
  } finally {
    globalThis.fetch = original;
  }
}

const VISITOR = { 'cf-connecting-ip': '203.0.113.7', 'x-forwarded-for': '6.6.6.6, 203.0.113.7', 'user-agent': 'ua', referer: 'https://ref.test/' };

test('/go: one signed call with the Cloudflare address, a 302 and the visitor cookie', async () => {
  const { result, calls } = await withFetch(
    () => Response.json({ kind: 'REDIRECT', url: 'https://wa.me/8801700000000', handle: 'a', promo_code: 'X' }),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123', { headers: { ...VISITOR, cookie: 'mkt_vid=v-1' } }), ENV),
  );
  assert.equal(result.status, 302);
  assert.equal(result.headers.get('location'), 'https://wa.me/8801700000000');
  assert.equal(result.headers.get('cache-control'), 'no-store');
  assert.match(result.headers.get('set-cookie'), /^mkt_vid=v-1; Path=\/go; Max-Age=31536000; Secure; HttpOnly; SameSite=Lax$/);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://api.test/v1/public/market/go/ABC123');
  const body = calls[0].init.body;
  assert.deepEqual(JSON.parse(body), { ip: '203.0.113.7', ua: 'ua', referrer: 'https://ref.test/', vid: 'v-1' });
  assert.ok(signed(calls[0].init.headers['x-market-signature'], `go.ABC123.${body}`));

  // A relative fallback keeps the promo code; a non-https address is refused; no key = no call.
  // Listings B6: a REDIRECT to an https page is the seller's own website (the API checks it).
  const fallback = await withFetch(
    () => Response.json({ kind: 'FALLBACK', url: '/@a', handle: 'a', promo_code: 'SAVE10' }),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123'), ENV),
  );
  assert.equal(fallback.result.headers.get('location'), 'https://ecomsbd.com/@a?code=SAVE10');
  const evil = await withFetch(
    () => Response.json({ kind: 'REDIRECT', url: 'http://evil.test/', handle: null, promo_code: null }),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123'), ENV),
  );
  assert.equal(evil.result.headers.get('location'), 'https://ecomsbd.com/deals');
  const website = await withFetch(
    () => Response.json({ kind: 'REDIRECT', url: 'https://sita.example.com/kurti', handle: null, promo_code: null }),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123'), ENV),
  );
  assert.equal(website.result.headers.get('location'), 'https://sita.example.com/kurti');
  const escaped = await withFetch(
    () => Response.json({ kind: 'FALLBACK', url: 'https://sita.example.com/kurti', handle: null, promo_code: null }),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123'), ENV),
  );
  assert.equal(escaped.result.headers.get('location'), 'https://ecomsbd.com/deals');
  const nokey = await withFetch(
    () => Response.json({}),
    () => worker.fetch(new Request('https://ecomsbd.com/go/ABC123'), { ...ENV, MARKET_LINK_HMAC_KEY: 'short' }),
  );
  assert.equal(nokey.calls.length, 0);
  assert.equal(nokey.result.headers.get('location'), 'https://ecomsbd.com/deals');
  assert.match(nokey.result.headers.get('set-cookie'), /^mkt_vid=[0-9a-f-]{36};/);
  const bad = await withFetch(() => Response.json({}), () => worker.fetch(new Request('https://ecomsbd.com/go/bad%20code!'), ENV));
  assert.equal(bad.calls.length, 0);
  assert.equal((await worker.fetch(new Request('https://ecomsbd.com/go/ABC', { method: 'POST' }), ENV)).status, 405);
});

test('the order post: known fields only, signed with the Cloudflare address, answered no-store', async () => {
  const form = { link_code: 'ABC', name: 'A', phone: '01700000000', address: 'Road 1', district: 'Dhaka', items: [{ quantity: 1 }], note: null, hp: null };
  const { result, calls } = await withFetch(
    () => Response.json({ ok: true }, { status: 201 }),
    () =>
      worker.fetch(
        new Request('https://ecomsbd.com/o/cotton-1/order', {
          method: 'POST',
          headers: VISITOR,
          body: JSON.stringify({ ...form, ip: '1.1.1.1', listing_slug: 'other', extra: 1 }),
        }),
        ENV,
      ),
  );
  assert.equal(result.status, 201);
  assert.equal(result.headers.get('cache-control'), 'no-store');
  assert.deepEqual(await result.json(), { ok: true });
  assert.equal(calls[0].url, 'https://api.test/v1/public/market/landing-orders');
  const body = calls[0].init.body;
  assert.deepEqual(JSON.parse(body), { ...form, listing_slug: 'cotton-1', ip: '203.0.113.7' });
  assert.ok(signed(calls[0].init.headers['x-market-signature'], `landing.${body}`));

  const post = (path, body) => worker.fetch(new Request(`https://ecomsbd.com${path}`, { method: 'POST', body }), ENV);
  assert.equal((await post('/o/cotton-1/order', 'not json')).status, 400);
  assert.equal((await post('/o/cotton-1/order', '[1]')).status, 400);
  assert.equal((await post('/o/cotton-1/order', 'x'.repeat(5000))).status, 400);
  assert.equal((await post('/o/ab/order', '{}')).status, 400);
  assert.equal((await worker.fetch(new Request('https://ecomsbd.com/o/cotton-1/order'), ENV)).status, 405);
  const nokey = await withFetch(() => Response.json({}), () => worker.fetch(new Request('https://ecomsbd.com/o/cotton-1/order', { method: 'POST', body: '{}' }), { ...ENV, MARKET_LINK_HMAC_KEY: undefined }));
  assert.equal(nokey.result.status, 503);
  assert.equal(nokey.calls.length, 0);
});

test('every other request is the static assets', async () => {
  for (const path of ['/', '/sell', '/o/cotton-1', '/go', '/gox/1']) {
    const response = await worker.fetch(new Request(`https://ecomsbd.com${path}`), ENV);
    assert.equal(await response.text(), 'asset', path);
  }
});

test('no static page has a Next Link to an address that leaves for the app (its prefetch would too)', async () => {
  const { readdirSync } = await import('node:fs');
  const appBound = new Set([...workspaceRoutes(new URL('.', WEB).pathname.replace(/^\/([A-Za-z]:)/, '$1')), 'ecomsbd', 'c', 'shop']);
  const files = [
    ...readdirSync(new URL('components/site/', WEB)).filter((name) => name.endsWith('.tsx')).map((name) => `components/site/${name}`),
    'app/ecomsbd-support/support.tsx',
    'app/terms/page.tsx',
    'app/privacy-policy/page.tsx',
    'app/account-deletion/page.tsx',
    'app/(network)/shells.tsx',
    'app/(network)/deal-cards.tsx',
  ];
  for (const file of files) {
    for (const [, href] of read(file).matchAll(/<Link\b[^>]*\bhref="(\/[^"]*)"/g)) {
      const first = href.split(/[/?#]/)[1] ?? '';
      assert.ok(!appBound.has(first), `${file}: <Link href="${href}"> goes to the app on the static site; use <a>`);
    }
  }
});

test('Bangla headings and sublines keep their last two words together', () => {
  const nbsp = String.fromCharCode(0xa0);
  const sub = 'ecomsbd দুজনকে মেলায়, ঠিক রাখে।';
  const out = keepLastWords(sub);
  assert.equal(out.split(nbsp).length, 2, 'one non-breaking space');
  assert.ok(out.endsWith(`ঠিক${nbsp}রাখে।`));
  assert.equal(out.replace(nbsp, ' '), sub, 'nothing else changes');
  // English, and Bangla of one or two words, stay as they are.
  assert.equal(keepLastWords('Sellers bring products. Creators bring buyers.'), 'Sellers bring products. Creators bring buyers.');
  assert.equal(keepLastWords('আমি সেলার'), 'আমি সেলার');
  assert.equal(keepLastWords(''), '');
});

test('S6: every segment prefetch file is also at the flat name the router asks for', () => {
  const out = mkdtempSync(join(tmpdir(), 'site-'));
  try {
    mkdirSync(join(out, 'terms', '__next.terms'), { recursive: true });
    mkdirSync(join(out, 'terms', 'bn', '__next.terms', 'bn'), { recursive: true });
    writeFileSync(join(out, 'terms', '__next.terms', '__PAGE__.txt'), 'en');
    writeFileSync(join(out, 'terms', 'bn', '__next.terms', 'bn', '__PAGE__.txt'), 'bn');
    writeFileSync(join(out, 'terms', '__next._tree.txt'), 'tree');
    assert.equal(flattenSegmentFiles(out), 2);
    assert.equal(readFileSync(join(out, 'terms', '__next.terms.__PAGE__.txt'), 'utf8'), 'en');
    assert.equal(readFileSync(join(out, 'terms', 'bn', '__next.terms.bn.__PAGE__.txt'), 'utf8'), 'bn');
    // The folders stay, for routers that ask for them.
    assert.equal(readFileSync(join(out, 'terms', '__next.terms', '__PAGE__.txt'), 'utf8'), 'en');
  } finally {
    rmSync(out, { recursive: true, force: true });
  }
});

test('E4: the closed directory carries no status badge', () => {
  assert.doesNotMatch(read('components/site/ExplorePage.tsx'), /<StatusBadge/);
});

test('E9: /deals is for search only while a deal is live, in every place at once', () => {
  const hidden = headersFile();
  const listed = headersFile(true);
  for (const path of ['/deals', '/bn/deals']) {
    assert.ok(hidden.includes(`${path}\n  X-Robots-Tag: noindex, nofollow`), path);
    assert.ok(!listed.includes(`${path}\n  X-Robots-Tag`), path);
    // One deal's shell stays out of search either way.
    assert.ok(listed.includes(`${path}/*\n  X-Robots-Tag: noindex, nofollow`), path);
  }
  assert.match(read('app/sitemap.ts'), /DEALS_LISTED \? \[deals\.en, deals\.bn\]/);
  for (const page of ['app/(network)/deals/page.site.tsx', 'app/(network)/bn/deals/page.site.tsx']) {
    assert.match(read(page), /DEALS_LISTED \? about : \{ \.\.\.about, robots: \{ index: false, follow: false \} \}/);
  }
  assert.match(read('scripts/site-build.mjs'), /SITE_LIVE_DEALS: dealsListed \? '1' : '0'/);
});

test('G1: every Bangla page of the static site says lang="bn", the legal ones too', () => {
  const out = mkdtempSync(join(tmpdir(), 'site-'));
  try {
    for (const folder of ['bn', 'terms', '_next']) mkdirSync(join(out, folder));
    const html = '<!DOCTYPE html><html lang="en"><body></body></html>';
    const pages = { 'bn.html': 'bn', 'bn/sell.html': 'bn', 'terms/bn.html': 'bn', 'terms.html': 'en', 'index.html': 'en' };
    for (const page of Object.keys(pages)) writeFileSync(join(out, page), html);
    writeFileSync(join(out, '_next', 'bn.js'), 'lang="en"');
    assert.equal(setBanglaLang(out), 3);
    for (const [page, lang] of Object.entries(pages)) {
      assert.ok(readFileSync(join(out, page), 'utf8').includes(`<html lang="${lang}"`), page);
    }
  } finally {
    rmSync(out, { recursive: true, force: true });
  }
});

test('G3-G5: descriptions fit a search result, one heading on the home page, no note to ourselves', () => {
  for (const [locale, copy] of Object.entries(siteCopy)) {
    for (const [name, part] of Object.entries(copy)) {
      const description = part?.meta?.description ?? (name === 'meta' ? part.description : null);
      if (description) assert.ok(description.length <= 160, `${locale} ${name}: ${description.length}`);
    }
    assert.doesNotMatch(copy.home2.railNote, /until|instead|না হওয়া পর্যন্ত/i);
  }
  assert.equal(read('components/site/SiteHome.tsx').match(/<h1/g).length, 1);
  assert.equal(read('components/listings/ListingWizard.tsx').match(/<h1/g), null);
  // The public fees page has no shop to speak of.
  assert.match(read('components/site/FeesPage.tsx'), /note=\{plansCopy\[locale\]\.calcSample\}/);
});
