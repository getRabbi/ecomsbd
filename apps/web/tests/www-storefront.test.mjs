import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import nextConfig from '../next.config.ts';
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

test('ecomsbd-www holds only www.ecomsbd.com; the app Worker no longer lists www', () => {
  const www = jsonc('wrangler.www.jsonc');
  assert.equal(www.name, 'ecomsbd-www');
  assert.equal(www.main, 'www-worker/index.ts');
  assert.deepEqual(www.routes, [{ pattern: 'www.ecomsbd.com', custom_domain: true }]);
  assert.equal(www.assets, undefined);
  assert.equal(www.workers_dev, false);
  const app = jsonc('wrangler.jsonc');
  assert.deepEqual(app.routes.map((r) => r.pattern), ['ecomsbd.com', 'app.ecomsbd.com']);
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
  const onApp = redirects.filter((r) => !r.has || r.has.some((h) => h.type === 'host' && h.value === 'app.ecomsbd.com'));
  assert.deepEqual(onApp.map((r) => r.source), ['/u/:handle', '/bn/u/:handle', '/signup']);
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
