import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { browserRevalidates, REVALIDATE } from '../lib/browser-cache.ts';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const NEXT_PRERENDER = 's-maxage=31536000, stale-while-revalidate=2592000';

test('a prerendered page or RSC payload: browsers must revalidate', async () => {
  for (const type of ['text/html; charset=utf-8', 'text/x-component']) {
    const before = new Response('payload', {
      status: 200,
      headers: { 'Cache-Control': NEXT_PRERENDER, 'Content-Type': type, ETag: '"abc"' },
    });
    const after = browserRevalidates(before);
    assert.equal(after.headers.get('Cache-Control'), REVALIDATE);
    assert.equal(after.headers.get('Content-Type'), type, 'other headers stay');
    assert.equal(after.headers.get('ETag'), '"abc"', 'the ETag keeps revalidation cheap');
    assert.equal(after.status, 200);
    assert.equal(await after.text(), 'payload');
  }
  assert.equal(REVALIDATE, 'public, max-age=0, must-revalidate');
});

test('uncacheable, immutable or silent responses are left as they are', () => {
  for (const cacheControl of [
    'private, no-cache, no-store, max-age=0, must-revalidate',
    'no-store',
    'public, max-age=31536000, immutable',
    null,
  ]) {
    const headers = cacheControl ? { 'Cache-Control': cacheControl } : {};
    const response = new Response('x', { headers });
    assert.equal(browserRevalidates(response), response, String(cacheControl));
  }
});

test('the app Worker runs the generated OpenNext worker through the wrapper', () => {
  const config = read('wrangler.jsonc');
  assert.match(config, /"main": "app-worker\/index\.ts"/);
  const entry = read('app-worker/index.ts');
  assert.match(entry, /from '\.\.\/\.open-next\/worker\.js'/);
  assert.match(entry, /return browserRevalidates\(await app\.fetch\(request, env, ctx\)\)/);
  assert.doesNotMatch(entry, /from 'next/);
});
