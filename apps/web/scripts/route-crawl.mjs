#!/usr/bin/env node
/**
 * Round 2 F1 (docs/build/FIXES_R2_PROMPT.md, R5): crawl the local app as one signed-in role.
 *
 *   node --experimental-strip-types scripts/route-crawl.mjs --role seller  --auth qa-output/.auth-seller.json
 *   node --experimental-strip-types scripts/route-crawl.mjs --role creator --auth qa-output/.auth-creator.json
 *        [--base http://localhost:3000] [--out qa-output/f1]
 *
 * Playwright as in scripts/glass-check.mjs (PLAYWRIGHT_MODULE / CHROME_PATH); sessions saved by
 * scripts/glass-login.mjs --out <file>. Never types a password.
 *
 * For each app of the role (seller: Network, then Workstation; creator: Studio) it opens the app's
 * home, reads its nav, opens every nav item, then every in-page link (inside <main>) one level deep.
 * Each visit must: end in the expected app (the page's own app, or a shared page), answer without a
 * 404 or a redirect loop, show no "coming soon" text, and log no console error.
 * Writes <out>/crawl-<role>.json and exits 1 on any failure.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

import { audit } from './route-audit.mjs';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] !== undefined ? args[i + 1] : fallback;
};
const ROLE = opt('--role', 'seller');
const AUTH = opt('--auth', 'qa-output/.auth.json');
const BASE = opt('--base', 'http://localhost:3000').replace(/\/$/, '');
const OUT = opt('--out', 'qa-output/f1');
const HOMES = ROLE === 'creator' ? [['studio', '/studio']] : [['network', '/home'], ['workstation', '/dashboard']];

const SOON = /coming soon|শিগগিরই আসছে|শীঘ্রই আসছে|on its way|তৈরি হচ্ছে/i;
const NOT_FOUND = /this page could not be found|^404$/im;

/**
 * R5 exceptions inside <main>: an explicit Workstation line or button, the Home strip,
 * a landing guard. `from` app → `to` app, by link path prefix.
 */
const ALLOWED = [
  { from: 'network', to: 'workstation', prefix: '/money', why: 'Payments: COD stays in the Workstation (D8)' },
  { from: 'network', to: 'workstation', prefix: '/settings/', why: 'Settings: the pages of the Workstation\'s own rules (delivery, SMS, voice)' },
  { from: 'network', to: 'workstation', prefix: '/couriers', why: 'courier accounts live only in the Workstation (ledger gap)' },
  { from: 'network', to: 'workstation', prefix: '/orders', why: 'Home strip "Today in your Workstation" (D2)' },
  { from: 'network', to: 'workstation', prefix: '/dashboard', why: 'Home strip / Open Workstation' },
];

const { routes } = await audit();
function appOf(pathname) {
  const segs = pathname.split('/').filter(Boolean);
  let best = null;
  let bestScore = -1;
  for (const route of routes) {
    let score = 0;
    let ok = route.segments.length === segs.length;
    for (let i = 0; ok && i < route.segments.length; i += 1) {
      const r = route.segments[i];
      if (/^\[.+\]$/.test(r)) score += 1;
      else if (r === segs[i]) score += 10;
      else ok = false;
    }
    if (ok && score > bestScore) {
      best = route;
      bestScore = score;
    }
  }
  return best?.app ?? null;
}

const spec = process.env.PLAYWRIGHT_MODULE;
const { chromium } = spec ? await import(pathToFileURL(join(resolve(spec), 'index.mjs')).href) : await import('playwright');
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
const context = await browser.newContext({ storageState: AUTH, viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
let consoleErrors = [];
page.on('console', (msg) => {
  if (msg.type() === 'error') consoleErrors.push(msg.text().slice(0, 300));
});
page.on('pageerror', (err) => consoleErrors.push(String(err).slice(0, 300)));

const results = [];
const visited = new Set();

async function visit(href, expectApp, source) {
  consoleErrors = [];
  const row = { href, source, expectApp, ok: true, problems: [] };
  let response = null;
  try {
    response = await page.goto(BASE + href, { waitUntil: 'networkidle', timeout: 45_000 });
  } catch (err) {
    row.problems.push(/ERR_TOO_MANY_REDIRECTS/.test(String(err)) ? 'redirect loop' : `navigation: ${String(err).slice(0, 160)}`);
  }
  await page.waitForTimeout(800);
  const url = new URL(page.url());
  row.final = url.pathname + url.search;
  row.status = response?.status() ?? null;
  if (row.status === 404) row.problems.push('404');
  if (url.pathname.startsWith('/sign-in')) row.problems.push('signed out (session expired?)');
  const text = await page.locator('main').innerText().catch(() => '');
  if (NOT_FOUND.test(text) || (await page.title()).startsWith('404')) row.problems.push('404 page');
  if (SOON.test(text)) row.problems.push('"coming soon" text');
  const app = appOf(url.pathname);
  row.app = app;
  if (app !== expectApp && app !== 'shared') {
    const allowed = ALLOWED.find((a) => a.from === expectApp && a.to === app && href.startsWith(a.prefix));
    if (allowed) row.allowed = allowed.why;
    else row.problems.push(`left ${expectApp} for ${app ?? 'unknown'}`);
  }
  if (consoleErrors.length) row.problems.push(...consoleErrors.map((e) => `console: ${e}`));
  row.ok = row.problems.length === 0;
  results.push(row);
  console.log(`${row.ok ? 'ok  ' : 'FAIL'} ${href} → ${row.final}${row.problems.length ? '  ' + row.problems.join(' | ') : ''}`);
  return row;
}

/** Internal links: `nav` = the app's sidebar / tab bar; `main` = the page body. */
async function links(scope) {
  const selector = scope === 'nav' ? 'nav a[href], aside a[href]' : 'main a[href]';
  const hrefs = await page.locator(selector).evaluateAll((els) => els.map((a) => a.getAttribute('href')));
  return [...new Set(hrefs.filter((h) => h && h.startsWith('/') && !h.startsWith('//')))];
}

for (const [app, home] of HOMES) {
  await visit(home, app, 'home');
  const navItems = (await links('nav')).filter((h) => {
    const target = appOf(h.split(/[?#]/)[0]);
    return target === app || target === 'shared';
  });
  for (const item of navItems) {
    if (visited.has(item)) continue;
    visited.add(item);
    const row = await visit(item, app, `nav of ${app}`);
    if (!row.ok && row.problems.includes('404')) continue;
    for (const link of await links('main')) {
      if (visited.has(link)) continue;
      visited.add(link);
      await visit(link, app, item);
      await page.goto(BASE + item, { waitUntil: 'networkidle', timeout: 45_000 }).catch(() => {});
    }
  }
}

await browser.close();
mkdirSync(OUT, { recursive: true });
const file = join(OUT, `crawl-${ROLE}.json`);
writeFileSync(file, JSON.stringify(results, null, 2));
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length} visits, ${failed.length} failed → ${file}`);
process.exitCode = failed.length ? 1 : 0;
