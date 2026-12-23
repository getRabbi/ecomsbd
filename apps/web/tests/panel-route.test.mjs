import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { apiRoot, panelBase } from '../lib/admin-links.ts';
import { keepAddress, panelApi, panelRoute } from '../lib/panel-route.ts';

/** The staff panel answers on its secret address only. The address here is made up. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const APP = 'https://app.ecomsbd.com';
const HOME = '/staff-door-tests';
const env = { ADMIN_PATH: 'staff-door-tests', API_BASE_URL: 'https://api.example.com/v1' };
const at = (path, use = env) => panelRoute(`${APP}${path}`, use);
const NOWHERE = { kind: 'page', url: `${APP}/_no-such-page`, address: null };

test('the address shows the panel, page by page', () => {
  assert.deepEqual(at(HOME), { kind: 'page', url: `${APP}/admin`, address: HOME });
  assert.deepEqual(at(`${HOME}/`), { kind: 'page', url: `${APP}/admin`, address: HOME });
  assert.deepEqual(at(`${HOME}/promotions/1?_rsc=x`), { kind: 'page', url: `${APP}/admin/promotions/1?_rsc=x`, address: HOME });
  assert.deepEqual(at(`${HOME}/api/payments?state=ALL`), { kind: 'api', url: 'https://api.example.com/v1/admin/payments?state=ALL' });
});

test('/admin is an unknown page in every spelling', () => {
  for (const path of ['/admin', '/admin/', '/admin/payments', '/admin?x=1', '/Admin', '/%61dmin/payments', '//admin/payments', '/%2Fadmin', '/%5Cadmin', '/admin.rsc', '/x/../admin/payments', `${HOME}/../admin`, '/admin/api/me', '/admin%2Fpayments']) {
    assert.deepEqual(at(path), NOWHERE, path);
    assert.deepEqual(at(path, {}), NOWHERE, `${path} without an address`);
  }
});

test('nothing but the exact address is the panel', () => {
  for (const path of ['/STAFF-door-tests', '/%73taff-door-tests/payments', `${HOME}x`, `/x${HOME}`, `/${HOME}`, '/dashboard', '/', '/administrator', '/%']) {
    assert.deepEqual(at(path), { kind: 'other' }, path);
  }
  // No address, or one too short to be meant: no panel.
  for (const use of [{}, { ADMIN_PATH: '' }, { ADMIN_PATH: 'admin' }, { ADMIN_PATH: 'a/../dashboard' }]) {
    assert.deepEqual(at(HOME, use), { kind: 'other' });
  }
  assert.deepEqual(at(`${HOME}/api/me`, { ADMIN_PATH: env.ADMIN_PATH }), NOWHERE, 'no API to call');
});

test('a redirect of Next.js stays at the address', () => {
  const moved = (to, address = HOME) => keepAddress(new Response(null, { status: 307, headers: { Location: to } }), address).headers.get('Location');
  assert.equal(moved(`${APP}/admin/payments?_rsc=1`), `${APP}${HOME}/payments?_rsc=1`);
  assert.equal(moved('/admin'), HOME);
  assert.equal(moved('/administrator'), '/administrator');
  assert.equal(moved('/admin', null), '/admin');
});

test('an API call carries the login and nothing the API has no use for', async () => {
  let sent;
  const send = async (url, init) => {
    sent = { url, ...init };
    return new Response('{"ok":true}', { status: 201, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public' } });
  };
  const call = (init) => panelApi(new Request(`${APP}${HOME}/api/people`, init), 'https://api.example.com/v1/admin/people', send);
  const answer = await call({
    method: 'POST',
    body: '{"a":1}',
    headers: { Origin: APP, 'Content-Type': 'application/json', Cookie: 'CF_Authorization=x', 'Cf-Access-Jwt-Assertion': 'signed', Authorization: 'Bearer seller', 'X-Forwarded-For': '1.2.3.4' },
  });
  assert.equal(answer.status, 201);
  assert.equal(await answer.text(), '{"ok":true}');
  assert.equal(answer.headers.get('Cache-Control'), 'no-store');
  assert.deepEqual(Object.fromEntries(sent.headers), { 'content-type': 'application/json', 'cf-access-jwt-assertion': 'signed' });
  assert.equal(new TextDecoder().decode(sent.body), '{"a":1}');

  // The login is a cookie: a change sent by another site's page is refused before the API hears of it.
  for (const headers of [{}, { Origin: 'https://evil.example' }, { Origin: 'https://ecomsbd.com' }, { Origin: 'null' }]) {
    sent = null;
    assert.equal((await call({ method: 'POST', body: '{}', headers })).status, 403);
    assert.equal(sent, null);
  }
  assert.equal((await call({})).status, 201, 'reading needs no Origin');
  const down = await panelApi(new Request(`${APP}${HOME}/api/me`), 'https://api.example.com/v1/admin/me', () => Promise.reject(new Error('down')));
  assert.equal(down.status, 502);
});

test('the pages learn their address from the browser, never from a file', () => {
  assert.equal(panelBase(`${HOME}/promotions/1`), HOME);
  assert.deepEqual(apiRoot(`${HOME}/payments`, 'https://api.example.com/v1'), { root: `${HOME}/api`, direct: false });
  // Only a local `next dev`: it has no Worker in front.
  assert.deepEqual(apiRoot('/admin/payments', 'http://127.0.0.1:8000/v1'), { root: 'http://127.0.0.1:8000/v1/admin', direct: true });
  assert.doesNotMatch(read('wrangler.jsonc'), /"ADMIN_PATH"\s*:/);
  const entry = read('app-worker/index.ts');
  assert.match(entry, /panelRoute\(request\.url, env as PanelEnv\)/);
  assert.match(entry, /if \(panel\.kind === 'api'\) return panelApi\(request, panel\.url\)/);
});
