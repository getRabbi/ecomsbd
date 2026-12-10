import assert from 'node:assert/strict';
import { isAbsolute, join } from 'node:path';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';

import { paidWorkLive, parseSiteConfig } from '../../lib/site-config.ts';

/**
 * WP-S2 quality gate for the public site (/, /sell, /earn, /how-it-works,
 * /fees in English and Bangla), at 1366×650, 1440×900, 390×740 and 360×640:
 *
 *   (a) no empty vertical band over 120 px inside any section, nor inside a
 *       door, measured on screen while scrolling (so a held, scroll-driven
 *       section is judged by what it shows);
 *   (b) on a laptop, the hero's doors and object end within 15% of each other;
 *   (d) no sideways scroll; (e) no console errors or failed requests;
 *   (f) every status badge says what /v1/public/site-config says;
 *   (g) reduced motion and Save-Data: nothing loops, the still states show,
 *       and the hero's loop stops off screen;
 *   plus the page's own JavaScript stays within 15 KB (compressed) of a
 *   plain page of the same build (/ecomsbd-support).
 * (c), both role buttons in the first viewport, is tests/e2e/hero-fold.e2e.mjs.
 *
 * A browser check, so it is not in `npm test`. Against a running site:
 *
 *   SITE_URL=http://127.0.0.1:3100 SITE_CONFIG_URL=http://127.0.0.1:8787/v1/public/site-config \
 *     node --test tests/e2e/site-gate.e2e.mjs
 *
 * On ecomsbd.com the home pages are `/` and `/bn`: HOME_EN_PATH=/ HOME_BN_PATH=/bn.
 * PLAYWRIGHT_MODULE and CHROMIUM_PATH as in hero-fold.e2e.mjs.
 */

const SITE_URL = process.env.SITE_URL ?? 'http://127.0.0.1:3100';
const SITE_CONFIG_URL = process.env.SITE_CONFIG_URL ?? 'http://127.0.0.1:8787/v1/public/site-config';
const HOME_EN = process.env.HOME_EN_PATH ?? '/ecomsbd';
const HOME_BN = process.env.HOME_BN_PATH ?? '/ecomsbd/bn';
const BASELINE_PATH = '/ecomsbd-support';
const PAGES = [
  { name: 'home', path: HOME_EN, home: true },
  { name: 'home-bn', path: HOME_BN, home: true },
  { name: 'sell', path: '/sell', object: true },
  { name: 'sell-bn', path: '/bn/sell', object: true },
  { name: 'earn', path: '/earn', object: true },
  { name: 'earn-bn', path: '/bn/earn', object: true },
  { name: 'how', path: '/how-it-works' },
  { name: 'how-bn', path: '/bn/how-it-works' },
  { name: 'fees', path: '/fees' },
  { name: 'fees-bn', path: '/bn/fees' },
];
const VIEWPORTS = [
  { width: 1366, height: 650 },
  { width: 1440, height: 900 },
  { width: 390, height: 740 },
  { width: 360, height: 640 },
];
const MAX_BAND = 120;
const MAX_JS_OVER_BASELINE = 15 * 1024;

async function loadChromium() {
  const target = process.env.PLAYWRIGHT_MODULE ?? 'playwright';
  const specifier = isAbsolute(target) ? pathToFileURL(join(target, 'index.mjs')).href : target;
  const loaded = await import(specifier);
  return loaded.chromium ?? loaded.default.chromium;
}

let browser;
let config;
let baselineJs;

before(async () => {
  const chromium = await loadChromium();
  browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
  const response = await fetch(SITE_CONFIG_URL);
  config = parseSiteConfig(response.ok ? await response.json() : null);
});

after(async () => {
  await browser?.close();
});

async function open(viewport, path, options = {}) {
  const phone = viewport.width < 900;
  const context = await browser.newContext({
    viewport,
    deviceScaleFactor: phone ? 2 : 1,
    isMobile: phone,
    hasTouch: phone,
    reducedMotion: options.reducedMotion ?? 'no-preference',
  });
  if (options.saveData) {
    await context.addInitScript(() => {
      Object.defineProperty(navigator, 'connection', { configurable: true, value: { saveData: true } });
    });
  }
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  page.on('console', (message) => message.type() === 'error' && errors.push(message.text()));
  page.on('response', (response) => response.status() >= 400 && errors.push(`${response.status()} ${response.url()}`));
  const response = await page.goto(SITE_URL + path, { waitUntil: 'networkidle' });
  assert.equal(response?.status(), 200, `${path} answers 200`);
  await page.evaluate(() => document.fonts.ready);
  return { context, page, errors };
}

/** Script bytes on the wire (compressed), as the browser saw them. */
async function scriptBytes(page) {
  return page.evaluate(() =>
    performance
      .getEntriesByType('resource')
      .filter((entry) => entry.initiatorType === 'script')
      .reduce((sum, entry) => sum + (entry.encodedBodySize || entry.transferSize || 0), 0),
  );
}

/**
 * Scrolls the page through and, at every stop, measures the tallest run of
 * screen rows inside one section (or one door) where nothing is drawn: no
 * text, image, icon or painted box. Returns the worst band per block.
 */
async function emptyBands(page) {
  return page.evaluate(async (step) => {
    const frame = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const alpha = (color) => {
      const match = color.match(/rgba?\(([^)]+)\)/);
      if (!match) return color === 'transparent' ? 0 : 1;
      const parts = match[1].split(/[,\s/]+/).filter(Boolean);
      return parts.length > 3 ? parseFloat(parts[3]) : 1;
    };
    const backdrop = (element) => {
      for (let node = element.parentElement; node; node = node.parentElement) {
        const bg = getComputedStyle(node).backgroundColor;
        if (alpha(bg) > 0) return bg;
      }
      return 'rgb(255, 255, 255)';
    };
    const painted = (element) => {
      const style = getComputedStyle(element);
      if (style.boxShadow !== 'none' || style.backgroundImage !== 'none') return true;
      for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
        if (
          parseFloat(style[`border${side}Width`]) > 0 &&
          style[`border${side}Style`] !== 'none' &&
          alpha(style[`border${side}Color`]) > 0
        ) {
          return true;
        }
      }
      return alpha(style.backgroundColor) > 0 && style.backgroundColor !== backdrop(element);
    };
    const REPLACED = new Set(['IMG', 'VIDEO', 'CANVAS', 'IFRAME', 'INPUT', 'SELECT', 'TEXTAREA', 'svg']);

    const roots = [
      ...document.querySelectorAll('main section:not(section section), body footer, article[data-role]'),
    ].map((node, index) => ({
      node,
      name: `${node.tagName.toLowerCase()}#${node.id || node.getAttribute('data-role') || index}`,
      worst: { gap: 0, at: 0 },
    }));
    const items = [];
    for (const root of roots.filter((r) => r.node.tagName !== 'ARTICLE')) {
      const walker = document.createTreeWalker(root.node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.nodeType === Node.TEXT_NODE) {
          if (node.textContent.trim()) items.push({ text: node, owner: node.parentElement });
        } else if (REPLACED.has(node.tagName) && !(node.tagName === 'svg' && node.parentElement.closest('svg'))) {
          items.push({ element: node, owner: node });
        } else if (node.namespaceURI === 'http://www.w3.org/1999/xhtml' && painted(node)) {
          items.push({ element: node, owner: node });
        }
      }
    }
    for (const item of items) {
      item.roots = roots.filter((root) => root.node !== item.owner && root.node.contains(item.owner));
    }
    const header = document.querySelector('[data-site] > header');
    const range = document.createRange();

    const height = document.documentElement.scrollHeight;
    for (let y = 0; y <= height - innerHeight + step; y += step) {
      window.scrollTo({ top: Math.min(y, height - innerHeight), behavior: 'instant' });
      await frame();
      const top0 = header ? header.getBoundingClientRect().bottom : 0;
      const boxes = new Map(roots.map((root) => [root, []]));
      for (const item of items) {
        if (!item.owner.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
        let rects;
        if (item.text) {
          range.selectNodeContents(item.text);
          rects = [...range.getClientRects()];
        } else {
          rects = [item.element.getBoundingClientRect()];
        }
        for (const rect of rects) {
          if (rect.width < 1 || rect.height < 1 || rect.right <= 0 || rect.left >= innerWidth) continue;
          for (const root of item.roots) boxes.get(root).push([rect.top, rect.bottom]);
        }
      }
      for (const root of roots) {
        const box = root.node.getBoundingClientRect();
        const top = Math.max(box.top, top0);
        const bottom = Math.min(box.bottom, innerHeight);
        if (bottom - top <= step / 2 || box.height === 0) continue;
        const spans = boxes
          .get(root)
          .map(([a, b]) => [Math.max(a, top), Math.min(b, bottom)])
          .filter(([a, b]) => b > a)
          .sort((p, q) => p[0] - q[0]);
        let cursor = top;
        const note = (gap, at) => {
          if (gap > root.worst.gap) root.worst = { gap: Math.round(gap), at: Math.round(at + scrollY) };
        };
        for (const [a, b] of spans) {
          if (a > cursor) note(a - cursor, cursor);
          cursor = Math.max(cursor, b);
        }
        if (bottom > cursor) note(bottom - cursor, cursor);
      }
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
    return roots.map((root) => ({ name: root.name, ...root.worst }));
  }, 60);
}

/** (f): the status the badge shows for a feature, from the API's answer. */
function expectedStatus(feature) {
  if (feature === 'paid_work') return paidWorkLive(config) ? 'LIVE' : 'EARLY_ACCESS';
  return config.status[feature];
}

test('a plain page of the same build sets the JavaScript baseline', async () => {
  const { context, page } = await open({ width: 1440, height: 900 }, BASELINE_PATH);
  baselineJs = await scriptBytes(page);
  assert.ok(baselineJs > 0);
  await context.close();
});

for (const viewport of VIEWPORTS) {
  for (const target of PAGES) {
    test(`${target.name} at ${viewport.width}×${viewport.height}: no empty band, no overflow, no errors`, async () => {
      const desktop = viewport.width >= 900;
      const { context, page, errors } = await open(viewport, target.path);

      if (target.home && desktop) {
        // (b) the three hero columns end level.
        const heights = await page.evaluate(() =>
          ['#door-seller', '#door-creator', '[data-hero-col="object"] [data-loop]'].map(
            (selector) => document.querySelector(selector)?.getBoundingClientRect().height ?? 0,
          ),
        );
        assert.ok(Math.min(...heights) > 0, `hero columns are drawn: ${heights}`);
        const spread = Math.max(...heights) / Math.min(...heights);
        assert.ok(spread <= 1.15, `hero door/object heights ${heights.map(Math.round)} differ by ${Math.round((spread - 1) * 100)}%`);
      }

      if (viewport.width === 1440) {
        // (f) badges match the API.
        const badges = await page.evaluate(() =>
          [...document.querySelectorAll('[data-status]')].map((node) => ({
            status: node.getAttribute('data-status'),
            feature: node.getAttribute('data-feature'),
          })),
        );
        for (const badge of badges) {
          if (!badge.feature) {
            assert.notEqual(badge.status, 'LIVE', 'a LIVE badge names its feature');
            continue;
          }
          assert.equal(badge.status, expectedStatus(badge.feature), `${target.path}: ${badge.feature}`);
        }
        // The page's own JavaScript.
        const js = await scriptBytes(page);
        assert.ok(
          js - baselineJs <= MAX_JS_OVER_BASELINE,
          `${target.path}: ${(js / 1024).toFixed(1)} KB of script, ${((js - baselineJs) / 1024).toFixed(1)} KB over the baseline`,
        );
      }

      // (a) no empty band while scrolling through.
      const bands = await emptyBands(page);
      const wide = bands.filter((band) => band.gap > MAX_BAND);
      assert.deepEqual(wide, [], `${target.path}: empty bands over ${MAX_BAND}px`);

      // (d) no sideways scroll, with every section drawn.
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(overflow <= 0, `${target.path}: ${overflow}px of sideways scroll`);

      // (e) nothing failed.
      assert.deepEqual(errors, [], `${target.path}: console errors`);
      await context.close();
    });
  }
}

// (g) still states.
const OBJECT_PAGES = PAGES.filter((target) => target.home || target.object);
for (const viewport of [VIEWPORTS[1], VIEWPORTS[2]]) {
  for (const target of PAGES) {
    test(`${target.name} at ${viewport.width}×${viewport.height}, reduced motion: nothing moves, final states show`, async () => {
      const { context, page, errors } = await open(viewport, target.path, { reducedMotion: 'reduce' });
      await page.evaluate(async () => {
        for (let y = 0; y < document.documentElement.scrollHeight; y += 400) {
          window.scrollTo({ top: y, behavior: 'instant' });
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }
      });
      const running = await page.evaluate(() =>
        document
          .getAnimations()
          .filter((animation) => animation.playState === 'running')
          .map((animation) => animation.animationName ?? animation.constructor.name),
      );
      assert.deepEqual(running, [], `${target.path}: animations under reduced motion`);
      if (OBJECT_PAGES.includes(target)) await assertFinalState(page);
      // Pinned (sticky) sections are let go: no track taller than its content.
      const tracks = await page.evaluate(() =>
        [...document.querySelectorAll('main section')].filter((node) => {
          const sticky = [...node.querySelectorAll('*')].some((child) => getComputedStyle(child).position === 'sticky');
          return sticky;
        }).length,
      );
      assert.equal(tracks, 0, `${target.path}: no section is held on screen`);
      assert.deepEqual(errors, []);
      await context.close();
    });
  }
}

async function assertFinalState(page) {
  const state = await page.evaluate(() => {
    const object = document.querySelector('[data-loop]');
    if (!object) return null;
    const shown = (node) => {
      for (let n = node; n && n !== object.parentElement; n = n.parentElement) {
        // A side the page does not emphasise is dimmed a little (0.9+), never hidden.
        if (parseFloat(getComputedStyle(n).opacity) < 0.85) return false;
      }
      return true;
    };
    const leaves = [...object.querySelectorAll('span, strong')].filter((n) => n.children.length === 0 && n.textContent.trim());
    return {
      commission: leaves.filter((n) => n.textContent.trim().startsWith('+')).map(shown),
      price: leaves.filter((n) => n.textContent.includes('৳')).some(shown),
    };
  });
  assert.ok(state, 'the hero object is on the page');
  assert.deepEqual(state.commission, [true], 'the commission line shows, still');
  assert.ok(state.price, 'the price shows');
}

for (const target of OBJECT_PAGES.slice(0, 2)) {
  test(`${target.name}: Save-Data stops the loop; off screen it pauses`, async () => {
    const saving = await open({ width: 1440, height: 900 }, target.path, { saveData: true });
    const loops = (page) =>
      page.evaluate(() =>
        document
          .getAnimations()
          .filter((animation) => animation.playState === 'running' && animation.effect?.getTiming().iterations === Infinity).length,
      );
    assert.equal(await saving.page.getAttribute('[data-site]', 'data-save-data'), '');
    assert.equal(await loops(saving.page), 0, 'no loop with Save-Data');
    await assertFinalState(saving.page);
    await saving.context.close();

    const normal = await open({ width: 1440, height: 900 }, target.path);
    assert.ok((await loops(normal.page)) > 0, 'the hero loop runs in view');
    await normal.page.evaluate(() => window.scrollTo({ top: 2400, behavior: 'instant' }));
    await normal.page.waitForTimeout(300);
    assert.equal(await normal.page.getAttribute('[data-loop]', 'data-paused'), '');
    assert.equal(await loops(normal.page), 0, 'the loop pauses off screen');
    await normal.context.close();
  });
}
