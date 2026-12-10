import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { isAbsolute, join } from 'node:path';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';

/**
 * WP-S1b, extended in WP-S2 ("Two doors"): the first glance on ecomsbd.com.
 * Without scrolling, at three laptops (1366×650, 1366×600, 1440×900) and two phones
 * (390×740, 360×640), in Bangla and English, a visitor sees what ecomsbd is,
 * the headline (two lines at most on a laptop, three on a phone), the subline,
 * and a button for each role: the doors' own buttons on a laptop, the compact
 * "I'm a seller / I'm a creator" row on a phone when the doors sit lower.
 *
 * A browser check, so it is not in `npm test`. Run it against a running site:
 *
 *   SITE_URL=http://127.0.0.1:3100 node --test tests/e2e/hero-fold.e2e.mjs
 *
 * `playwright` is not an app dependency: point PLAYWRIGHT_MODULE at an
 * installed copy (a package name or a path to its folder) and, if its own
 * browser is not downloaded, CHROMIUM_PATH at a Chromium executable.
 * SHOTS_DIR saves each first viewport as a PNG.
 */

const SITE_URL = process.env.SITE_URL ?? 'http://127.0.0.1:3100';
// On the apex `/` and `/bn` are rewritten to these; a local server serves them as they are.
const PAGES = {
  en: process.env.HOME_EN_PATH ?? '/ecomsbd',
  bn: process.env.HOME_BN_PATH ?? '/ecomsbd/bn',
};
const VIEWPORTS = [
  { name: 'laptop', width: 1366, height: 650, maxTitleLines: 2 },
  // Pilot prep: a short laptop window (browser chrome, a docked taskbar).
  { name: 'short laptop', width: 1366, height: 600, maxTitleLines: 2 },
  { name: 'desktop', width: 1440, height: 900, maxTitleLines: 2 },
  { name: 'phone', width: 390, height: 740, maxTitleLines: 3 },
  { name: 'small phone', width: 360, height: 640, maxTitleLines: 3 },
];

async function loadChromium() {
  const target = process.env.PLAYWRIGHT_MODULE ?? 'playwright';
  const specifier = isAbsolute(target) ? pathToFileURL(join(target, 'index.mjs')).href : target;
  const loaded = await import(specifier);
  return loaded.chromium ?? loaded.default.chromium;
}

let browser;

before(async () => {
  const chromium = await loadChromium();
  browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
});

after(async () => {
  await browser?.close();
});

for (const viewport of VIEWPORTS) {
  for (const [locale, path] of Object.entries(PAGES)) {
    test(`${locale} at ${viewport.width}×${viewport.height}: the first viewport says what, why and who`, async () => {
      const phone = viewport.width < 900;
      const context = await browser.newContext({
        viewport: { width: viewport.width, height: viewport.height },
        deviceScaleFactor: phone ? 2 : 1,
        reducedMotion: 'reduce',
      });
      const page = await context.newPage();
      await page.goto(SITE_URL + path, { waitUntil: 'networkidle' });
      await page.evaluate(() => document.fonts.ready);

      const inView = async (selector) => {
        const box = await page.locator(selector).first().boundingBox();
        assert.ok(box, `${selector} is rendered`);
        return box.y >= 0 && box.y + box.height <= viewport.height && box.x >= 0 && box.x + box.width <= viewport.width;
      };

      for (const role of ['seller', 'creator']) {
        // Only the buttons a visitor can see count (the phone row is hidden on a laptop).
        assert.ok(await inView(`[data-hero-cta="${role}"]:visible`), `the ${role} button is inside the first viewport`);
      }
      if (!phone) {
        // On a laptop it is the door's own button, not a jump link.
        for (const role of ['seller', 'creator']) {
          assert.ok(await inView(`#door-${role} [data-hero-cta="${role}"]`), `the ${role} door's button is in view`);
        }
      }
      assert.ok(await inView('#hero-title'), 'the headline is inside the first viewport');
      assert.ok(await inView('[data-hero="what"]'), 'what ecomsbd is: inside the first viewport');
      assert.ok(await inView('[data-hero="lead"]'), 'the subline is inside the first viewport');

      const lines = await page.locator('#hero-title').evaluate((node) => {
        const style = getComputedStyle(node);
        return Math.round(node.getBoundingClientRect().height / parseFloat(style.lineHeight));
      });
      assert.ok(lines <= viewport.maxTitleLines, `headline is ${lines} lines (max ${viewport.maxTitleLines})`);

      if (process.env.SHOTS_DIR) {
        mkdirSync(process.env.SHOTS_DIR, { recursive: true });
        await page.screenshot({ path: join(process.env.SHOTS_DIR, `hero-${locale}-${viewport.width}x${viewport.height}.png`) });
      }
      await context.close();
    });
  }
}
