import assert from 'node:assert/strict';
import { isAbsolute, join } from 'node:path';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';

/**
 * Site polish S3: Home never paints a different layout, old copy or an empty card
 * while it loads. `/v1/me` and the overview are held back 2.5 s each; the page is
 * sampled every 100 ms:
 * - before `/me` answers: only a skeleton (no setup checklist, no "no creators yet",
 *   no greeting);
 * - after `/me`, before the overview: the overview's skeleton, never "No orders yet"
 *   or an empty team;
 * - at the end: the real blocks.
 *
 * Use a shop whose creator deals are OPEN (AUTH_STATE). A browser check, not in
 * `npm test`:
 *
 *   APP_URL=http://localhost:3100 AUTH_STATE=qa-output/.auth-seller.json node --test tests/e2e/home-loading.e2e.mjs
 */

const APP_URL = (process.env.APP_URL ?? 'http://localhost:3100').replace(/\/$/, '');
const AUTH_STATE = process.env.AUTH_STATE;
const HOLD_MS = 2500;

async function loadPlaywright() {
  const target = process.env.PLAYWRIGHT_MODULE ?? 'playwright';
  const specifier = isAbsolute(target) ? pathToFileURL(join(target, 'index.mjs')).href : target;
  const loaded = await import(specifier);
  return loaded.chromium ? loaded : loaded.default;
}

let browser;
before(async () => {
  const pw = await loadPlaywright();
  browser = await pw.chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
});
after(async () => {
  await browser?.close();
});

test('Home shows only skeletons until its data answers', { skip: !AUTH_STATE && 'set AUTH_STATE' }, async () => {
  for (const width of [390, 1440]) {
    const context = await browser.newContext({ storageState: AUTH_STATE, viewport: { width, height: 900 } });
    const page = await context.newPage();
    const answered = { me: 0, overview: 0 };
    await page.route(/\/v1\/me(\?|$)/, async (route) => {
      await new Promise((ok) => setTimeout(ok, HOLD_MS));
      await route.continue();
    });
    await page.route(/\/v1\/market\/seller\/overview/, async (route) => {
      await new Promise((ok) => setTimeout(ok, HOLD_MS));
      await route.continue();
    });
    page.on('response', (response) => {
      const url = response.url();
      if (/\/v1\/me(\?|$)/.test(url)) answered.me = Date.now();
      if (/\/v1\/market\/seller\/overview/.test(url)) answered.overview = Date.now();
    });
    await page.goto(`${APP_URL}/home`, { waitUntil: 'commit' });
    const frames = [];
    const started = Date.now();
    while (Date.now() - started < HOLD_MS * 2 + 8000) {
      const frame = await page.evaluate(() => ({
        setup: Boolean(document.querySelector('[data-testid="home-setup"]:not([hidden])')),
        greeting: Boolean(document.querySelector('.header__title')),
        teamEmpty: Boolean(document.querySelector('[data-testid="home-team"] p.card__hint')),
        overviewData: Boolean(document.querySelector('[data-testid="home-overview"] .statgrid:not([aria-hidden]) .stat__value')),
        overviewSkeleton: Boolean(document.querySelector('[data-testid="home-overview-skeleton"]')),
        overview: Boolean(document.querySelector('[data-testid="home-overview"]')),
        noOrders: /No orders yet|এখনো কোনো অর্ডার নেই/.test(document.querySelector('[data-testid="home-overview"]')?.textContent ?? ''),
      }));
      frames.push({ t: Date.now(), ...frame });
      if (answered.overview && Date.now() - answered.overview > 1500) break;
      await page.waitForTimeout(100);
    }
    assert.ok(answered.me, '/me answered');
    const beforeMe = frames.filter((f) => f.t < answered.me);
    assert.ok(beforeMe.length > 5, 'sampled before /me answered');
    for (const f of beforeMe) {
      assert.equal(f.setup, false, `${width}: setup checklist painted before /me`);
      assert.equal(f.teamEmpty, false, `${width}: team card painted before /me`);
      assert.equal(f.overview, false, `${width}: overview painted before /me`);
    }
    if (answered.overview) {
      const between = frames.filter((f) => f.t > answered.me + 200 && f.t < answered.overview);
      for (const f of between) {
        if (!f.overview) continue;
        assert.equal(f.overviewData, false, `${width}: overview numbers before the overview answered`);
        assert.equal(f.noOrders, false, `${width}: "No orders yet" before the overview answered`);
        assert.equal(f.teamEmpty, false, `${width}: "no creators yet" before the overview answered`);
      }
      assert.ok(between.some((f) => f.overviewSkeleton), `${width}: the overview skeleton showed while loading`);
    }
    await context.close();
  }
});
