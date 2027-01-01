import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import nextConfig from '../next.config.ts';
import { redirectsFile } from '../scripts/site-build.mjs';
import worker, { apexLocation } from '../www-worker/index.ts';

/**
 * Operator 2026-12-11: www.ecomsbd.com is its own tiny Worker (`ecomsbd-www`,
 * a 301 to the apex for every request), and every public creator storefront
 * is served by the static site: the app answers `/u/{handle}` with a 301 to
 * `ecomsbd.com/@{handle}` from its config, and the static storefront shell
 * shows the same channel page as the app's server render.
 */

const WEB = new URL('..', import.meta.url);
const read = (path) => readFileSync(new URL(path, WEB), 'utf8');
const jsonc = (path) => JSON.parse(read(path).replace(/^\s*\/\/.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, ''));

test('www answers every request with a 301 to the apex, same path and query', async () => {
  const cases = [
    ['https://www.ecomsbd.com/sell', 'https://ecomsbd.com/sell'],
    ['https://www.ecomsbd.com/', 'https://ecomsbd.com/'],
    ['http://www.ecomsbd.com/sell?x=1&y=a%20b', 'https://ecomsbd.com/sell?x=1&y=a%20b'],
    ['https://www.ecomsbd.com/bn/@rimi?code=AB12', 'https://ecomsbd.com/bn/@rimi?code=AB12'],
    // The host is fixed: a path that looks like another host stays on the apex.
    ['https://www.ecomsbd.com//evil.example/x', 'https://ecomsbd.com//evil.example/x'],
  ];
  for (const [from, to] of cases) {
    assert.equal(apexLocation(from), to);
    for (const method of ['GET', 'HEAD', 'POST']) {
      const response = await worker.fetch(new Request(from, { method }));
      assert.equal(response.status, 301, `${method} ${from}`);
      assert.equal(response.headers.get('location'), to);
      assert.equal(await response.text(), '');
    }
  }
});

test('ecomsbd-www holds only www.ecomsbd.com; the app Worker only app.ecomsbd.com', () => {
  const www = jsonc('wrangler.www.jsonc');
  assert.equal(www.name, 'ecomsbd-www');
  assert.equal(www.main, 'www-worker/index.ts');
  assert.deepEqual(www.routes, [{ pattern: 'www.ecomsbd.com', custom_domain: true }]);
  assert.equal(www.assets, undefined);
  assert.equal(www.workers_dev, false);
  const app = jsonc('wrangler.jsonc');
  // Step 2.5: the apex is the static site's alone, so `wrangler deploy` of the app cannot take it back.
  assert.deepEqual(app.routes.map((r) => r.pattern), ['app.ecomsbd.com']);
  const site = jsonc('wrangler.site.jsonc');
  assert.ok(!site.routes.some((r) => r.pattern === 'www.ecomsbd.com'));
});

function matches(source, path) {
  // Enough of path-to-regexp for these sources: `:name` is one segment.
  const pattern = source.replace(/:[a-z]+\*/g, '.*').replace(/:[a-z]+/g, '[^/]+');
  return new RegExp(`^${pattern}$`).test(path);
}

test('the app sends /u/{handle} to the static storefront with a 301, media kit excluded', async () => {
  const redirects = await nextConfig.redirects();
  const storefront = redirects.filter((r) => /\/u\/:handle$/.test(r.source));
  assert.deepEqual(
    storefront.map(({ source, destination, statusCode, has }) => ({ source, destination, statusCode, has })),
    [
      {
        source: '/u/:handle',
        destination: 'https://ecomsbd.com/@:handle',
        statusCode: 301,
        has: [{ type: 'host', value: 'app.ecomsbd.com' }],
      },
      {
        source: '/bn/u/:handle',
        destination: 'https://ecomsbd.com/bn/@:handle',
        statusCode: 301,
        has: [{ type: 'host', value: 'app.ecomsbd.com' }],
      },
    ],
  );
  for (const rule of storefront) assert.equal(rule.permanent, undefined, 'statusCode, not permanent (308)');
  // The media kit stays on the app: the static shell sends `/@{handle}/media-kit` there.
  const onApp = redirects.filter((r) => !r.has?.some((h) => h.type === 'host') || r.has.some((h) => h.type === 'host' && h.value === 'app.ecomsbd.com'));
  assert.equal(onApp.length, redirects.length, 'every rule is for the app host (or any host)');
  for (const path of ['/u/rimi/media-kit', '/bn/u/rimi/media-kit']) {
    assert.ok(!onApp.some((r) => matches(r.source, path)), path);
  }
  assert.ok(storefront.every((r) => matches(r.source, r.source.replace(':handle', 'rimi'))));
});

test('the static storefront shell and the server render share one channel page', () => {
  const shells = read('app/(network)/shells.tsx');
  const views = read('app/(network)/views.tsx');
  const channel = read('app/(network)/channel-views.tsx');
  assert.match(channel, /export function ChannelBody\(/);
  assert.doesNotMatch(channel, /use(State|Effect)\(|'use client'/);
  assert.match(views, /<ChannelBody store=\{store\} channel=\{channel\} locale=\{locale\} tab=\{tab\} videos=\{videos\} \/>/);
  assert.match(shells, /<ChannelBody\s+store=\{store\}\s+channel=\{store\.channel\}/);
  // The Videos tab reads the full list the way the server render does.
  assert.match(shells, /\/creators\/\$\{encodeURIComponent\(found\.handle\)\}\/videos/);
  assert.match(views, /\/creators\/\$\{encodeURIComponent\(store\.handle\)\}\/videos/);
});

test('step 2.5: the app answers the removed public pages with a 301 to the same path on ecomsbd.com', async () => {
  const redirects = await nextConfig.redirects();
  const site = redirects.filter((r) => r.destination.startsWith('https://ecomsbd.com') && !r.source.includes('/u/'));
  const sources = site.map((r) => r.source);
  for (const prefix of ['', '/bn']) {
    for (const path of ['/sell', '/fees', '/how-it-works', '/explore', '/earn', '/deals', '/deals/:slug', '/shop/:slug', '/o/:slug']) {
      const rule = site.find((r) => r.source === `${prefix}${path}`);
      assert.ok(rule, `${prefix}${path}`);
      assert.equal(rule.destination, `https://ecomsbd.com${prefix}${path}`);
      assert.equal(rule.statusCode, 301);
      assert.deepEqual(rule.has, [{ type: 'host', value: 'app.ecomsbd.com' }]);
    }
  }
  assert.deepEqual(sources.filter((s) => s.startsWith('/ecomsbd')), ['/ecomsbd', '/ecomsbd/bn']);
  // The order form's API route and the media kit stay on the app.
  for (const path of ['/o/abc/order', '/bn/o/abc/order', '/u/rimi/media-kit', '/go/AB12CD', '/studio', '/']) {
    assert.ok(!redirects.some((r) => matches(r.source, path)), path);
  }
  // No apex or www host rule is left, and the apex home is not rewritten any more.
  const config = readFileSync(new URL('../next.config.ts', import.meta.url), 'utf8');
  assert.doesNotMatch(config, /'www\.ecomsbd\.com'|PUBLIC_HOST|WWW_HOST/);
  const rewrites = await nextConfig.rewrites();
  assert.deepEqual(rewrites.beforeFiles, []);
});

/** Follows an address over both Workers: the site's `_redirects`, the app's config redirects. */
async function follow(start) {
  const site = redirectsFile().split('\n').filter((line) => line && !line.startsWith('#')).map((line) => line.split(' '));
  const app = await nextConfig.redirects();
  const pattern = (source) => new RegExp(`^${source.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '(?<splat>.*)').replace(/:([a-z]+)/g, '(?<$1>[^/]+)')}$`);
  const fill = (to, groups) => to.replace(/:([a-z]+)/g, (whole, name) => groups?.[name] ?? whole);
  let url = new URL(start);
  const hops = [];
  for (;;) {
    const onApp = url.host === 'app.ecomsbd.com';
    const rules = onApp ? app.map((r) => [r.source, r.destination, r.statusCode ?? 307]) : site.map(([from, to, code]) => [from, to, Number(code)]);
    const rule = rules.find(([from]) => pattern(from).test(url.pathname));
    if (!rule) return { hops, file: null, url };
    const to = fill(rule[1], url.pathname.match(pattern(rule[0])).groups);
    if (rule[2] === 200) return { hops, file: to, url };
    url = new URL(to, url);
    hops.push(url.href);
    assert.ok(hops.length < 5, `a loop: ${start} -> ${hops.join(' -> ')}`);
  }
}

test('B1: a shop page opens on the site, at most one hop away, and never loops', async () => {
  for (const prefix of ['', '/bn']) {
    // Served by the site itself (the shell says "not found" for an unknown shop).
    assert.deepEqual((await follow(`https://ecomsbd.com${prefix}/shop/x`)).hops, []);
    const old = await follow(`https://app.ecomsbd.com${prefix}/shop/x`);
    assert.deepEqual(old.hops, [`https://ecomsbd.com${prefix}/shop/x`]);
    assert.equal(old.file, `${prefix}/shell/shop`);
    assert.match(read(`app/(network)${prefix}/shell/shop/page.site.tsx`), /<ShopShell locale=/);
  }
  assert.match(read('app/(network)/shells.tsx'), /\/sellers\/\$\{encodeURIComponent/);
});

test('no public address is sent back and forth between the site and the app', async () => {
  const app = await nextConfig.redirects();
  const sources = [...app.map((r) => r.source), ...redirectsFile().split('\n').filter((l) => l && !l.startsWith('#')).map((l) => l.split(' ')[0])];
  for (const source of new Set(sources)) {
    const path = source.replace(/\*/g, 'x').replace(/:[a-z]+/g, 'x');
    for (const host of ['https://ecomsbd.com', 'https://app.ecomsbd.com']) await follow(`${host}${path}`);
  }
});
