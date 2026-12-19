import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { safeHref } from '../lib/admin-links.ts';

/**
 * Pilot prep: the admin Early access page. An admin token (never a seller
 * session), kept in the tab's memory only; links a creator typed open only
 * as http(s); the page lives on the app origin and is never cached or indexed.
 */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('only http(s) channel links become anchors', () => {
  assert.equal(safeHref('https://youtube.com/@creator'), 'https://youtube.com/@creator');
  assert.equal(safeHref('http://facebook.com/page'), 'http://facebook.com/page');
  for (const value of ['javascript:alert(1)', 'data:text/html,x', 'ftp://x.example', 'not a link', '']) {
    assert.equal(safeHref(value), null, value);
  }
});

test('the admin page uses the admin token and keeps it in memory only', async () => {
  const page = await read('../app/admin/early-access/page.tsx');
  const client = await read('../lib/admin-api.ts');
  const frame = await read('../components/admin/AdminConsole.tsx');
  for (const source of [page, client, frame]) {
    assert.doesNotMatch(source, /localStorage|sessionStorage|document\.cookie/);
    assert.doesNotMatch(source, /@\/lib\/session|@\/lib\/api'|getAccessToken/);
  }
  assert.match(client, /'X-Admin-Token': token/);
  assert.match(frame, /type="password"/);
  // Approve / Decline only where the API says the row can be decided.
  assert.match(page, /row\.decidable && canDecide \? \(/);
  assert.match(page, /\/early-access\/\$\{row\.id\}\/\$\{approve \? 'approve' : 'decline'\}/);
  assert.match(page, /`\/tenants\/\$\{tenantId\}\/test`/);
  // No browser dialogs: a reason field instead of a prompt.
  assert.doesNotMatch(page, /window\.(prompt|confirm|alert)\(/);
  assert.match(page, /safeHref\(link\)/);
  assert.match(page, /rel="noopener noreferrer nofollow"/);
});

test('admin pages live on the app origin and are never cached or indexed', async () => {
  const config = await read('../next.config.ts');
  // The workspace route list lives in workspace-routes.mjs (shared with the static site's _redirects).
  const routes = await read('../workspace-routes.mjs');
  assert.match(routes, /'signup',\s*\/\/ Pilot prep[^\n]*\n\s*'admin',/);
  assert.match(config, /source: '\/admin\/:path\*',\s*headers: \[\s*\{ key: 'Cache-Control', value: 'no-store' \}/);
  assert.match(config, /\{ key: 'X-Robots-Tag', value: 'noindex, nofollow' \}/);
  const layout = await read('../app/admin/layout.tsx');
  assert.match(layout, /robots: \{ index: false, follow: false \}/);
  assert.doesNotMatch(layout, /SessionProvider/);
});
