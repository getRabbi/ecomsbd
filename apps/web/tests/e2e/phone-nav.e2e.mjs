import assert from 'node:assert/strict';
import { isAbsolute, join } from 'node:path';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';

/**
 * Site polish S2: the phone navigation of the signed-in apps, with touch.
 * On an iPhone 13, a Pixel 7 and a 360 px phone: the Seller (and, with CREATOR_STATE,
 * the Creator) app shows five bottom tabs of at least 44 px; ☰ and "More" open the
 * drawer; it closes by scrim tap, ✕ and Escape; focus stays inside while it is open;
 * the page is locked only while it is visible; a link in it navigates and closes it;
 * no page is wider than the screen.
 *
 * A browser check, so it is not in `npm test`. Run it against a running app with a
 * saved sign-in (Playwright storage state):
 *
 *   APP_URL=http://localhost:3100 AUTH_STATE=qa-output/.auth-seller.json \
 *   [CREATOR_STATE=qa-output/.auth-creator.json] node --test tests/e2e/phone-nav.e2e.mjs
 *
 * PLAYWRIGHT_MODULE / CHROMIUM_PATH as in hero-fold.e2e.mjs.
 */

const APP_URL = (process.env.APP_URL ?? 'http://localhost:3100').replace(/\/$/, '');
const AUTH_STATE = process.env.AUTH_STATE;
const CREATOR_STATE = process.env.CREATOR_STATE;

async function loadPlaywright() {
  const target = process.env.PLAYWRIGHT_MODULE ?? 'playwright';
  const specifier = isAbsolute(target) ? pathToFileURL(join(target, 'index.mjs')).href : target;
  const loaded = await import(specifier);
  return loaded.chromium ? loaded : loaded.default;
}

let pw;
let browser;

before(async () => {
  pw = await loadPlaywright();
  browser = await pw.chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
});

after(async () => {
  await browser?.close();
});

function phones() {
  return [
    ['iPhone 13', pw.devices['iPhone 13']],
    ['Pixel 7', pw.devices['Pixel 7']],
    ['360 px', { viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 }],
  ];
}

async function open(state, device, path) {
  const context = await browser.newContext({ ...device, storageState: state });
  const page = await context.newPage();
  await page.goto(APP_URL + path, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('[data-testid="bottom-tabs"]', { timeout: 60_000 });
  return { context, page };
}

const drawerShown = (page) =>
  page.evaluate(() => {
    const box = document.querySelector('[data-testid="app-drawer"]')?.getBoundingClientRect();
    return Boolean(box && box.right > 100 && box.left >= -1);
  });
const locked = (page) => page.evaluate(() => getComputedStyle(document.documentElement).overflow === 'hidden');

async function checkApp(name, state, path, tabCount = 5) {
  for (const [phone, device] of phones()) {
    await test(`${name} on ${phone}`, async () => {
      const { context, page } = await open(state, device, path);
      try {
        // Bottom tabs: five, each a real tap target, inside the screen.
        const tabs = await page.$$eval('.bottomtabs__tab', (els) => els.map((el) => el.getBoundingClientRect().toJSON()));
        assert.equal(tabs.length, tabCount);
        const width = page.viewportSize().width;
        for (const box of tabs) {
          assert.ok(box.height >= 44, `tab ${box.height}px high`);
          assert.ok(box.right <= width + 1, 'tab inside the screen');
        }
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        assert.ok(overflow <= 1, `page ${overflow}px wider than the screen`);

        // ☰ opens; the page is locked; focus is inside.
        assert.equal(await drawerShown(page), false, 'drawer hidden at first');
        assert.equal(await locked(page), false, 'page scrolls while the drawer is closed');
        await page.tap('[data-testid="drawer-open"]');
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), true, '☰ opens the drawer');
        assert.equal(await locked(page), true, 'page locked while the drawer is open');
        for (let i = 0; i < 25; i += 1) await page.keyboard.press('Tab');
        assert.ok(await page.evaluate(() => Boolean(document.activeElement?.closest('[data-testid="app-drawer"]'))), 'focus stays in the drawer');

        // Scrim tap closes.
        await page.tap('.shell__scrim', { position: { x: width - 20, y: 300 } });
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), false, 'scrim tap closes');
        assert.equal(await locked(page), false, 'page unlocked after closing');

        // "More" opens (the Studio has Profile there, and only ☰); ✕ closes.
        await page.tap(name === 'Creator' ? '[data-testid="drawer-open"]' : '[data-testid="bottom-more"]');
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), true, 'More opens the drawer');
        await page.tap('[data-testid="drawer-close"]');
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), false, '✕ closes');

        // Escape closes.
        await page.tap('[data-testid="drawer-open"]');
        await page.waitForTimeout(300);
        await page.keyboard.press('Escape');
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), false, 'Escape closes');

        // A link in the drawer navigates and closes it.
        await page.tap('[data-testid="drawer-open"]');
        await page.waitForTimeout(300);
        const before = new URL(page.url()).pathname;
        const link = page.locator('[data-testid="app-drawer"] .navlink:not([aria-current="page"])').first();
        await link.tap();
        await page.waitForURL((url) => url.pathname !== before, { timeout: 30_000 });
        await page.waitForTimeout(300);
        assert.equal(await drawerShown(page), false, 'navigating closes the drawer');
        assert.equal(await locked(page), false, 'page unlocked after navigating');
      } finally {
        await context.close();
      }
    });
  }
}

test('Seller app: bottom tabs and drawer', { skip: !AUTH_STATE && 'set AUTH_STATE' }, async () => {
  await checkApp('Seller', AUTH_STATE, '/home');
});

test('Creator app: bottom tabs and drawer', { skip: !CREATOR_STATE && 'set CREATOR_STATE' }, async () => {
  await checkApp('Creator', CREATOR_STATE, '/studio');
});
