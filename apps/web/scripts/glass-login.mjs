/**
 * Saves a signed-in browser session for the glass program's screenshots. Run it yourself, once
 * (Playwright as in scripts/glass-check.mjs: PLAYWRIGHT_MODULE / CHROME_PATH):
 *
 *   node scripts/glass-login.mjs [--base http://localhost:3000] [--out qa-output/.auth.json]
 *
 * A browser window opens on the local app's sign-in page. Sign in to the TEST shop there. When the
 * app has left /sign-in, the script saves cookies and local storage to --out (git-ignored: qa-output/)
 * and closes. It never sees or stores a password; nothing is typed by the script.
 */
import { mkdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] !== undefined ? args[i + 1] : fallback;
};
const BASE = opt('--base', 'http://localhost:3000').replace(/\/$/, '');
const OUT = opt('--out', 'qa-output/.auth.json');

const spec = process.env.PLAYWRIGHT_MODULE;
const { chromium } = spec ? await import(pathToFileURL(join(resolve(spec), 'index.mjs')).href) : await import('playwright');
const browser = await chromium.launch({ headless: false, executablePath: process.env.CHROME_PATH || undefined });
const context = await browser.newContext({ viewport: { width: 1280, height: 860 } });
const page = await context.newPage();
await page.goto(`${BASE}/sign-in`);
console.log('Sign in to the test shop in the browser window (10 minutes)…');

const AUTH_PAGES = /^\/(sign-in|sign-up|auth|verify|reset)/;
// Done only when the app's own origin shows a page that is not a sign-in step: Google's
// sign-in (accounts.google.com/v3/signin/...) also "left /sign-in" but holds no session yet.
const appOrigin = new URL(BASE).origin;
const signedIn = () => {
  const url = new URL(page.url());
  return url.origin === appOrigin && !AUTH_PAGES.test(url.pathname);
};
const deadline = Date.now() + 10 * 60_000;
while (!signedIn()) {
  if (Date.now() > deadline) throw new Error('No sign-in within 10 minutes; nothing saved.');
  await page.waitForTimeout(1000);
}
await page.waitForLoadState('networkidle').catch(() => {});
mkdirSync(dirname(OUT), { recursive: true });
await context.storageState({ path: OUT });
console.log(`Saved the session to ${OUT} (landed on ${new URL(page.url()).pathname}).`);
await browser.close();
