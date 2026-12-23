import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { safeHref } from '../lib/admin-links.ts';

/**
 * The staff panel's frame and its Early access page. The login in front of the panel or an
 * emergency key (never a seller session), the key kept in the tab's memory only; links a creator
 * typed open only as http(s); the pages are never cached or indexed and `/admin` is no address.
 */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('only http(s) channel links become anchors', () => {
  assert.equal(safeHref('https://youtube.com/@creator'), 'https://youtube.com/@creator');
  assert.equal(safeHref('http://facebook.com/page'), 'http://facebook.com/page');
  for (const value of ['javascript:alert(1)', 'data:text/html,x', 'ftp://x.example', 'not a link', '']) {
    assert.equal(safeHref(value), null, value);
  }
});

test('the panel opens by the login, and keeps an emergency key in memory only', async () => {
  const page = await read('../app/admin/early-access/page.tsx');
  const client = await read('../lib/admin-api.ts');
  const frame = await read('../components/admin/AdminConsole.tsx');
  for (const source of [page, client, frame]) {
    assert.doesNotMatch(source, /localStorage|sessionStorage|document\.cookie/);
    assert.doesNotMatch(source, /@\/lib\/session|@\/lib\/api'|getAccessToken/);
  }
  assert.match(client, /if \(token\) headers\['X-Admin-Token'\] = token/);
  assert.match(frame, /adminRequest<Identity>\(null, '\/me'\)/);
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

test('panel pages are never cached or indexed, and no link names /admin', async () => {
  const config = await read('../next.config.ts');
  // The workspace route list (the static site's _redirects): it must not say where the panel was.
  assert.doesNotMatch(await read('../workspace-routes.mjs'), /admin/);
  assert.match(config, /source: '\/admin\/:path\*',\s*headers: \[\s*\{ key: 'Cache-Control', value: 'no-store' \}/);
  assert.match(config, /\{ key: 'X-Robots-Tag', value: 'noindex, nofollow' \}/);
  const layout = await read('../app/admin/layout.tsx');
  assert.match(layout, /robots: \{ index: false, follow: false \}/);
  assert.doesNotMatch(layout, /SessionProvider/);
  for (const page of ['coupons', 'promotions', 'promotions/[id]', 'access-requests', 'people']) {
    assert.doesNotMatch(await read(`../app/admin/${page}/page.tsx`), /href=[{"'`]+\/admin/, page);
  }
  assert.doesNotMatch(await read('../components/admin/AdminConsole.tsx'), /'\/admin/);
});
