import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { bootApp, bootKeys, canonicalKey, createGetHub, readParts } from '../lib/get-hub.ts';

/** Speed run 2 (2026-12-16): one bootstrap for the shell, one batch per render's GETs. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const tick = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));

/** An NDJSON answer, optionally split mid-line to prove the reader joins chunks. */
function ndjson(lines, { status = 200, split = false } = {}) {
  const text = lines.map((line) => JSON.stringify(line)).join('\n') + '\n';
  const chunks = split ? [text.slice(0, 7), text.slice(7, 30), text.slice(30)] : [text];
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, { status });
}

function harness({ batch, boot, now } = {}) {
  const calls = { one: [], batch: [], boot: [] };
  const hub = createGetHub({
    one: async (path, query) => {
      calls.one.push(path);
      return { from: 'one', path, query };
    },
    partPath: (path, query) => {
      if (path.startsWith('/no-batch')) return null;
      const search = new URLSearchParams(Object.entries(query ?? {})).toString();
      return `/v1${path}${search ? `?${search}` : ''}`;
    },
    batch: async (parts) => {
      calls.batch.push(parts);
      return batch ? batch(parts) : ndjson(parts.map((p, i) => ({ i, status: 200, body: { part: p } })));
    },
    boot: async (app) => {
      calls.boot.push(app);
      return boot ? boot(app) : ndjson([]);
    },
    settle: async (status, body) => {
      if (status >= 400) throw Object.assign(new Error(`status ${status}`), { status, body });
      return body;
    },
    windowMs: 5,
    keepMs: 1000,
    now,
  });
  return { hub, calls };
}

test('one read, one key: order and empty values do not matter', () => {
  assert.equal(canonicalKey('/x', { b: 2, a: 'y', c: '' }), canonicalKey('/x', { a: 'y', b: '2', d: null }));
  assert.notEqual(canonicalKey('/x', { a: 1 }), canonicalKey('/x', { a: 2 }));
  assert.deepEqual(Object.keys(bootKeys('network')), ['me', 'entitlements', 'network_access', 'unread_count', 'founding']);
  assert.ok(!('founding' in bootKeys('studio')));
});

test('the shell and the page share the bootstrap answer; a write forgets it', async () => {
  let clock = 0;
  const { hub, calls } = harness({
    now: () => clock,
    boot: () =>
      ndjson(
        [
          { i: 0, key: 'me', status: 200, body: { tenant_id: 't1' } },
          { i: 1, key: 'entitlements', status: 200, body: { plan: 'FREE' } },
          { i: 2, key: 'network_access', status: 403, body: { code: 'NO' } },
          { i: 3, key: 'unread_count', status: 200, body: { unread: 4 } },
        ],
        { split: true },
      ),
  });
  hub.startBoot('workstation');
  const [me, again, ent, unread] = await Promise.all([
    hub.get('/me'),
    hub.get('/me', {}),
    hub.get('/billing/entitlements'),
    hub.get('/notifications/unread-count', { app: 'workstation' }),
  ]);
  assert.deepEqual(me, { tenant_id: 't1' });
  assert.equal(again, me);
  assert.deepEqual(ent, { plan: 'FREE' });
  assert.deepEqual(unread, { unread: 4 });
  // A part's error is the route's own error.
  await assert.rejects(hub.get('/network/access'), (error) => error.status === 403);
  assert.deepEqual(calls.boot, ['workstation']);
  assert.deepEqual(calls.one, []);
  assert.deepEqual(calls.batch, []);

  // Later, or after a write, the same read goes to the API again.
  clock = 5000;
  await hub.get('/me');
  assert.equal(calls.one.length, 1);
  clock = 0;
  hub.startBoot('workstation');
  hub.forget();
  await hub.get('/billing/entitlements');
  assert.deepEqual(calls.one, ['/me', '/billing/entitlements']);
});

test('a bootstrap that fails, or leaves a part out, falls back to plain requests', async () => {
  const { hub, calls } = harness({
    boot: () => ndjson([{ i: 0, key: 'me', status: 200, body: { tenant_id: 't1' } }]),
  });
  hub.startBoot('studio');
  assert.deepEqual(await hub.get('/me'), { tenant_id: 't1' });
  const ent = await hub.get('/billing/entitlements');
  assert.equal(ent.from, 'one');

  const old = harness({ boot: () => new Response('not found', { status: 404 }) });
  old.hub.startBoot('network');
  assert.equal((await old.hub.get('/network/founding')).from, 'one');
  await tick(10);
  assert.equal(old.calls.one.length, 5);
});

test('GETs of one render travel as one batch; duplicates share a part; a lone GET goes alone', async () => {
  const { hub, calls } = harness();
  const answers = await Promise.all([
    hub.get('/orders', { limit: 5 }),
    hub.get('/money/summary'),
    hub.get('/orders', { limit: 5 }),
  ]);
  assert.deepEqual(calls.batch, [['/v1/orders?limit=5', '/v1/money/summary']]);
  assert.deepEqual(answers[0], { part: '/v1/orders?limit=5' });
  assert.equal(answers[2], answers[0]);
  assert.deepEqual(answers[1], { part: '/v1/money/summary' });

  await hub.get('/products');
  assert.deepEqual(calls.one, ['/products']);
  await hub.get('/no-batch/here');
  assert.deepEqual(calls.one, ['/products', '/no-batch/here']);
});

test('a failed batch or a missing part falls back; an aborted reader stops waiting', async () => {
  const broken = harness({ batch: () => new Response('', { status: 404 }) });
  const both = await Promise.all([broken.hub.get('/a'), broken.hub.get('/b')]);
  assert.deepEqual(both.map((x) => x.from), ['one', 'one']);

  const partial = harness({ batch: () => ndjson([{ i: 1, status: 500, body: { code: 'INTERNAL_ERROR' } }]) });
  const first = partial.hub.get('/a');
  const second = partial.hub.get('/b');
  assert.equal((await first).from, 'one');
  await assert.rejects(second, (error) => error.status === 500);

  const { hub } = harness();
  const controller = new AbortController();
  const read = hub.get('/slow', {}, controller.signal);
  hub.get('/other');
  controller.abort();
  await assert.rejects(read, (error) => error.name === 'AbortError');
});

test('NDJSON lines are read across chunk boundaries', async () => {
  const seen = [];
  await readParts(ndjson([{ i: 0, status: 200, body: 'a' }, { i: 1, status: 200, body: 'b' }], { split: true }), (part) =>
    seen.push(part.body),
  );
  assert.deepEqual(seen, ['a', 'b']);
});

test('a first load picks the bootstrap of the app it lands in', () => {
  assert.equal(bootApp('/studio/deals/x', 'CREATOR', null), 'studio');
  assert.equal(bootApp('/home', 'SELLER', null), 'network');
  assert.equal(bootApp('/creators/deals', null, null), 'network');
  assert.equal(bootApp('/dashboard', 'SELLER', null), 'workstation');
  assert.equal(bootApp('/notifications', 'CREATOR', 'workstation'), 'studio');
  assert.equal(bootApp('/team', 'SELLER', 'workstation'), 'workstation');
  assert.equal(bootApp('/team', 'SELLER', null), 'network');
});

test('wiring: the shell starts the bootstrap in render, every GET goes through the hub, writes forget', () => {
  const shop = read('lib/shop.tsx');
  assert.match(shop, /useState\(\(\) => startWorkspace\(userId, window\.location\.pathname, window\.location\.search\)\)/);
  // The login page starts the same one before it moves on; the shell then finds it started.
  assert.match(read('app/sign-in/page.tsx'), /startWorkspace\(session\.user\.id, path, [^\n]*\n\s*router\.replace\(land\)/);
  assert.match(shop, /forgetBootstrap\(\);\s*reload\(\);/);
  const api = read('lib/api.ts');
  assert.match(api, /get: <T>\(path: string, query\?: Query, signal\?: AbortSignal\) => hub\.get<T>/);
  assert.match(api, /if \(method !== 'GET'\) \{\s*\/\/[^\n]*\n\s*hub\.forget\(\);/);
  assert.match(api, /streamCall\('\/app\/batch'/);
  assert.match(api, /streamCall\('\/app\/bootstrap'/);
});

test('E1: the app starts once per page, and again for another person', async () => {
  let at = 0;
  const { hub, calls } = harness({ now: () => at });
  hub.startBoot('network', 'ayesha');
  hub.startBoot('network', 'ayesha');
  assert.deepEqual(calls.boot, ['network']);
  await tick(5);
  hub.startBoot('network', 'karim'); // Never the first person's answers.
  assert.equal(calls.boot.length, 2);
  await tick(5);
  at = 5000; // A later start (another page load in the same tab) asks again.
  hub.startBoot('network', 'karim');
  assert.equal(calls.boot.length, 3);
});
