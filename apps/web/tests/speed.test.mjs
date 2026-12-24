import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';

import { withQuietRetry } from '../lib/retry.ts';

/** Speed round (2026-12-15): P2 quiet GET retry, P3 hover prefetch, P4 skeletons. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const answer = (status) => ({ status, ok: status < 400 });
const NO_WAIT = [0, 0];

function sender(steps) {
  let calls = 0;
  const send = async () => {
    const step = steps[Math.min(calls, steps.length - 1)];
    calls += 1;
    if (step instanceof Error) throw step;
    return answer(step);
  };
  return { send, calls: () => calls };
}

test('P2: a GET with no answer (status 0) is tried again, quietly', async () => {
  const s = sender([new TypeError('Failed to fetch'), 200]);
  assert.equal((await withQuietRetry(s.send, undefined, NO_WAIT)).status, 200);
  assert.equal(s.calls(), 2);
});

test('P2: gateway 502/503/504 are retried; the third failure is shown', async () => {
  const s = sender([503, 502, 504, 200]);
  assert.equal((await withQuietRetry(s.send, undefined, NO_WAIT)).status, 504);
  assert.equal(s.calls(), 3);
  const net = sender([new TypeError('x'), new TypeError('x'), new TypeError('x')]);
  await assert.rejects(withQuietRetry(net.send, undefined, NO_WAIT), TypeError);
  assert.equal(net.calls(), 3);
});

test('P2: an API answer is final, and an aborted call is never retried', async () => {
  for (const status of [400, 401, 403, 404, 409, 500]) {
    const s = sender([status, 200]);
    assert.equal((await withQuietRetry(s.send, undefined, NO_WAIT)).status, status);
    assert.equal(s.calls(), 1, String(status));
  }
  const controller = new AbortController();
  controller.abort();
  const aborted = sender([new TypeError('aborted'), 200]);
  await assert.rejects(withQuietRetry(aborted.send, controller.signal, NO_WAIT));
  assert.equal(aborted.calls(), 1);
  const other = sender([new SyntaxError('bad json'), 200]);
  await assert.rejects(withQuietRetry(other.send, undefined, NO_WAIT), SyntaxError);
  assert.equal(other.calls(), 1);
});

test('P2: only GETs go through the retry', () => {
  const api = read('lib/api.ts');
  assert.match(api, /method === 'GET' \? await withQuietRetry\(send, options\.signal\) : await send\(\)/);
});

test('P3: the shell links prefetch on hover or focus, not on sight', () => {
  const shell = read('components/shell.tsx');
  assert.match(shell, /^import Link from '\.\/HoverLink';$/m);
  assert.doesNotMatch(shell, /from 'next\/link'/);
  const hover = read('components/HoverLink.tsx');
  assert.match(hover, /prefetch=\{prefetch === false \? false : hot \? prefetch \?\? null : false\}/);
  for (const handler of ['onMouseEnter', 'onFocus', 'onTouchStart']) assert.match(hover, new RegExp(handler));
});

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (path.endsWith('.tsx')) out.push(path);
  }
  return out;
}

test('P4: table rows load only inside tables; every other loading spot uses LoadingBlock', () => {
  const root = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
  const users = [...walk(join(root, 'components')), ...walk(join(root, 'app'))].filter((path) =>
    /<LoadingRows\b/.test(readFileSync(path, 'utf8')),
  );
  const names = users.map((path) => path.replaceAll('\\', '/').split('/apps/web/')[1]).sort();
  assert.deepEqual(names, ['app/(app)/(workstation)/orders/page.tsx', 'components/DataTable.tsx']);
});

test('P4: pages show a skeleton, not a blank screen, before /me answers', () => {
  assert.match(read('components/network/Access.tsx'), /if \(state === null\) return <PageSkeleton \/>;/);
  assert.match(read('app/(app)/(seller)/home/page.tsx'), /if \(!known\) \{[\s\S]*?return <PageSkeleton \/>;/);
  assert.match(read('app/(app)/(studio)/studio/page.tsx'), /if \(!me\) return <PageSkeleton \/>;/);
  const ui = read('components/ui.tsx');
  assert.match(ui, /export function LoadingBlock/);
  assert.match(ui, /export function PageSkeleton/);
});

test('a signed-in page opens its connections before its scripts have loaded', () => {
  const provider = read('lib/session.tsx').split('export function SessionProvider')[1].split('useState')[0];
  for (const url of ['supabaseUrl', 'apiBaseUrl']) {
    // The calls send no cookies: a connection opened with them would not be used.
    assert.ok(provider.includes(`preconnect(new URL(config.${url}).origin, { crossOrigin: 'anonymous' })`), url);
  }
});
