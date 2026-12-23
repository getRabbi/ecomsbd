import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { join, relative, sep } from 'node:path';
import { test } from 'node:test';

/**
 * The web and the phone are one account on one backend.
 *
 * Supabase signs the seller in; FastAPI owns every shop, permission and record.
 * These checks keep the web client on that path: Supabase for auth only, the
 * configured API for data, and a sign-out that ends this browser's session
 * rather than the seller's phone as well.
 */

const ROOT = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const SOURCE_DIRS = ['app', 'components', 'lib'];

async function sources() {
  const files = [];
  async function walk(dir) {
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) {
        await walk(path);
      } else if (/\.(ts|tsx)$/.test(entry.name)) {
        files.push(path);
      }
    }
  }
  for (const dir of SOURCE_DIRS) {
    await walk(join(ROOT, dir));
  }
  return Promise.all(
    files.map(async (path) => ({
      file: relative(ROOT, path).split(sep).join('/'),
      code: code(await readFile(path, 'utf8')),
    })),
  );
}

/**
 * Source with comments and template literals removed. The developer pages
 * show sellers copy-paste `fetch` examples for their own sites; those are text
 * the page renders, not calls this app makes.
 */
function code(source) {
  return source
    .replace(/`(?:\\[\s\S]|[^`\\])*`/g, '``')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '');
}

test('every sign-out ends this browser session only', async () => {
  const calls = [];
  for (const { file, code: source } of await sources()) {
    for (const match of source.matchAll(/\.auth\.signOut\(([^)]*)\)/g)) {
      calls.push({ file, args: match[1].trim() });
    }
  }
  // One place signs out, and it says so explicitly. supabase-js defaults to
  // `global`, which would sign the same account out on the phone too.
  assert.deepEqual(calls, [{ file: 'lib/supabase.ts', args: "{ scope: 'local' }" }]);
});

test('Supabase is used for authentication, never for business data', async () => {
  for (const { file, code: source } of await sources()) {
    assert.doesNotMatch(
      source,
      /(getSupabase\(\)|supabase|client)\s*\.\s*(from|rpc|channel|storage|schema)\b/,
      `${file} reaches Supabase data directly; business data goes through FastAPI`,
    );
    if (/@supabase\//.test(source)) {
      assert.ok(
        ['lib/supabase.ts', 'lib/session.tsx'].includes(file),
        `${file} imports Supabase; only the auth client and session may`,
      );
    }
  }
});

test('the only network calls go to the configured FastAPI', async () => {
  const callers = [];
  for (const { file, code: source } of await sources()) {
    if (/\bfetch\(/.test(source)) {
      callers.push(file);
    }
  }
  // lib/api.ts builds every URL from NEXT_PUBLIC_API_BASE_URL; the WhatsApp
  // signup helper is handed that same base by its caller. V5: the public
  // network pages (server-rendered, no session) read the public market API
  // from the same base in lib/network-api.ts, and nothing else. WP-M7.1
  // follow-up D3: the order form posts to this site's own `/o/{slug}/order`
  // route (same origin, relative), which signs it and calls that same API.
  // WP-S1/S2: the public site reads its config from that base in
  // lib/site-api.ts, and the site beacon posts its counts there too.
  // The staff panel's pages call the API through the panel's own address
  // (lib/admin-api.ts); the Worker passes those calls on (lib/panel-route.ts).
  // WP "Static public site": the two signed calls live in lib/market-link.ts
  // (shared with the site Worker, given the base by their callers); the static
  // site's live parts read site-config, and its market shells the public
  // market API, from NEXT_PUBLIC_API_BASE_URL in the browser.
  // S-4: the new homepage's deal and creator rails read that same public market API
  // (components/site/HomeLive.tsx, credentials omitted).
  assert.deepEqual(callers.sort(), [
    'app/(network)/landing-form.tsx',
    'app/(network)/shells.tsx',
    'components/site/HomeLive.tsx',
    'components/site/beacon.tsx',
    'components/site/live.tsx',
    'lib/admin-api.ts',
    'lib/api.ts',
    'lib/market-link.ts',
    'lib/network-api.ts',
    'lib/site-api.ts',
    'lib/whatsapp-signup.ts',
  ]);
  const site = await readFile(join(ROOT, 'lib/site-api.ts'), 'utf8');
  assert.equal((site.match(/fetch\(/g) ?? []).length, 1);
  assert.match(site, /fetch\(`\$\{config\.apiBaseUrl\}\$\{path\}`/);
  const beacon = await readFile(join(ROOT, 'components/site/beacon.tsx'), 'utf8');
  assert.equal((beacon.match(/fetch\(/g) ?? []).length, 1);
  assert.match(beacon, /const url = `\$\{config\.apiBaseUrl\}\/public\/site-events`;/);
  assert.match(beacon, /fetch\(url, /);
  const form = await readFile(join(ROOT, 'app/(network)/landing-form.tsx'), 'utf8');
  assert.deepEqual(
    [...form.matchAll(/fetch\(([^,]+),/g)].map((match) => match[1]),
    ['`/o/${encodeURIComponent(slug)}/order`'],
  );
  const admin = await readFile(join(ROOT, 'lib/admin-api.ts'), 'utf8');
  assert.equal((admin.match(/fetch\(/g) ?? []).length, 1);
  assert.match(admin, /apiRoot\(window\.location\.pathname, config\.apiBaseUrl\)/);
  assert.match(admin, /fetch\(`\$\{root\}\$\{path\}`/);
  assert.match(admin, /credentials: direct \? 'omit' : 'same-origin'/);
  const network = await readFile(join(ROOT, 'lib/network-api.ts'), 'utf8');
  assert.equal((network.match(/fetch\(/g) ?? []).length, 1);
  assert.match(network, /fetch\(`\$\{config\.apiBaseUrl\}\/public\/market\$\{path\}/);
  assert.match(network, /resolveGoWith\(config\.apiBaseUrl, /);
  assert.match(network, /postLandingOrderWith\(config\.apiBaseUrl, /);
  const link = await readFile(join(ROOT, 'lib/market-link.ts'), 'utf8');
  assert.deepEqual(
    [...link.matchAll(/fetch\(([^,]+),/g)].map((match) => match[1]),
    ['`${apiBase}/public/market/go/${code}`', '`${apiBase}/public/market/landing-orders`'],
  );
  const live = await readFile(join(ROOT, 'components/site/live.tsx'), 'utf8');
  assert.match(live, /const SITE_CONFIG_URL = `\$\{process\.env\.NEXT_PUBLIC_API_BASE_URL \?\? ''\}\/public\/site-config`;/);
  assert.deepEqual([...live.matchAll(/fetch\(([^,]+),/g)].map((match) => match[1]), ['SITE_CONFIG_URL']);
  const shells = await readFile(join(ROOT, 'app/(network)/shells.tsx'), 'utf8');
  assert.match(shells, /const API = `\$\{process\.env\.NEXT_PUBLIC_API_BASE_URL \?\? ''\}\/public\/market`;/);
  assert.deepEqual([...shells.matchAll(/fetch\(([^,]+),/g)].map((match) => match[1]), ['`${API}${path}`']);
  for (const source of [live, shells]) assert.match(source, /credentials: 'omit'/);

  const api = await readFile(join(ROOT, 'lib/api.ts'), 'utf8');
  assert.match(api, /const base = config\.apiBaseUrl/);
  // Speed run 2: the fourth is the shell's bootstrap and the page batch, same base.
  assert.equal((api.match(/fetch\(buildUrl\(/g) ?? []).length, 4);
});

test("a shop switch in one tab moves this browser's other tabs too", async () => {
  // The shop is bound to the Supabase session, which every tab shares. A tab
  // left on the old shop would show its name over the new shop's data.
  const shop = code(await readFile(join(ROOT, 'lib/shop.tsx'), 'utf8'));
  assert.match(shop, /api\.post\('\/auth\/select-tenant'[^;]*;\s*writePref\(LAST_SHOP_KEY, tenantId\)/);
  assert.match(shop, /addEventListener\('storage', onStorage\)/);
  assert.match(shop, /event\.key === LAST_SHOP_KEY\)\s*\{\s*forgetBootstrap\(\);\s*reload\(\);/);
});

test('no server-side data path exists beside the API', async () => {
  // V5 WP-M2.3 (spec §1.4, §5.2): `/go/{code}` and (WP-M7.1 follow-up D3) the
  // order form's signed post are the only route handlers. They reach nothing
  // but the public market API, through lib/network-api.ts.
  const allowedRoutes = ['app/go/[code]/route.ts', 'app/(network)/o/[slug]/order/route.ts'];
  for (const { file, code: source } of await sources()) {
    if (allowedRoutes.includes(file)) {
      const imports = [...source.matchAll(/from '([^']+)'/g)].map((match) => match[1]);
      assert.deepEqual(imports.sort(), ['@/lib/network-api', 'next/server'], `${file} imports`);
      assert.doesNotMatch(source, /\bfetch\(/, `${file} calls fetch itself`);
      continue;
    }
    assert.ok(!/(^|\/)route\.tsx?$/.test(file), `${file} is a route handler`);
    // The static site export's only route handlers write sitemap.xml and robots.txt.
    if (/(^|\/)route\.site\.tsx?$/.test(file)) {
      assert.ok(['app/sitemap.xml/route.site.ts', 'app/robots.txt/route.site.ts'].includes(file), `${file} is a static route`);
      assert.doesNotMatch(source, /fetch\(/, `${file} calls fetch`);
    }
    assert.doesNotMatch(source, /^\s*['"]use server['"]/m, `${file} declares a server action`);
  }
});
