/**
 * Glass program checks with Playwright (not a dependency of this app: install it outside the
 * repo, e.g. `npm i --prefix <dir> playwright@1.57.0`, and set PLAYWRIGHT_MODULE=<dir>/node_modules/playwright).
 * CHROME_PATH may point at a Chromium executable when Playwright's own download is absent.
 *
 *   node scripts/glass-check.mjs profile [--base http://localhost:3000] [--paths /,/sign-in] [--runs 3]
 *                                        [--out profile.json] [--compare base.json]
 *     Phone profile: 360×800, CPU throttle 6×, network 1.6 Mbps down / 750 kbps up, 150 ms latency,
 *     no cache. FCP, LCP, CLS, long tasks and TBT (ms, median of --runs), in two tiers:
 *       lite = localStorage glass:lite=1 and a 4-core / 4 GB device (kit never loads)
 *       full = hardwareConcurrency and deviceMemory forced to 8 (kit may load after first paint)
 *     --compare gates against an earlier --out: lite FCP/LCP/TBT within 5 %, CLS 0 in both tiers,
 *     full FCP within 10 % of lite. Exit 1 when the gate fails.
 *
 *   node scripts/glass-check.mjs shots --dir qa-output/p0 [--base ...] [--paths ...] [--auth qa-output/.auth.json]
 *     Full-page screenshots at 360×800 and 1440×900, English and Bangla (localStorage ecomsbd.locale),
 *     animations disabled. Signed-in paths need --auth (saved by scripts/glass-login.mjs).
 *
 *   node scripts/glass-check.mjs diff <dirA> <dirB>
 *     Pixel comparison of same-named PNGs. Exit 1 when any pair differs or is missing.
 */
import { mkdirSync, readdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [mode, ...rest] = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = rest.indexOf(name);
  return i >= 0 && rest[i + 1] !== undefined ? rest[i + 1] : fallback;
};
const BASE = opt('--base', 'http://localhost:3000').replace(/\/$/, '');
const PATHS = opt('--paths', '/,/sign-in,/terms,/deals').split(',').filter(Boolean);

async function chromium() {
  const spec = process.env.PLAYWRIGHT_MODULE;
  const mod = spec ? await import(pathToFileURL(join(resolve(spec), 'index.mjs')).href) : await import('playwright');
  const browser = await mod.chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  return browser;
}

const slug = (p) => (p === '/' ? 'index' : p.replace(/^\//, '').replace(/[^a-zA-Z0-9]+/g, '_'));
const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  return s.length ? s[Math.floor((s.length - 1) / 2)] : 0;
};

// Collected inside the page from first byte on.
const OBSERVE = () => {
  const m = { fcp: 0, lcp: 0, cls: 0, longTasks: 0, tbt: 0 };
  const tasks = [];
  window.__glassMetrics = m;
  window.__glassTasks = tasks;
  const on = (type, cb) => {
    try {
      new PerformanceObserver((list) => list.getEntries().forEach(cb)).observe({ type, buffered: true });
    } catch {}
  };
  on('paint', (e) => {
    if (e.name === 'first-contentful-paint') m.fcp = e.startTime;
  });
  on('largest-contentful-paint', (e) => (m.lcp = e.startTime));
  on('layout-shift', (e) => {
    if (!e.hadRecentInput) m.cls += e.value;
  });
  on('longtask', (e) => tasks.push([e.startTime, e.duration]));
};

async function profileOnce(browser, path, tier) {
  const context = await browser.newContext({ viewport: { width: 360, height: 800 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await context.addInitScript(OBSERVE);
  await context.addInitScript((t) => {
    const cores = t === 'full' ? 8 : 4;
    Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => cores });
    Object.defineProperty(navigator, 'deviceMemory', { get: () => cores });
    if (t === 'lite') localStorage.setItem('glass:lite', '1');
  }, tier);
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  await cdp.send('Network.emulateNetworkConditions', {
    offline: false,
    latency: 150,
    downloadThroughput: (1.6 * 1024 * 1024) / 8,
    uploadThroughput: (750 * 1024) / 8,
  });
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 6 });
  await page.goto(BASE + path, { waitUntil: 'load', timeout: 120_000 });
  await page.waitForTimeout(5000);
  const m = await page.evaluate(() => {
    const m = window.__glassMetrics;
    const after = window.__glassTasks.filter(([start]) => start >= m.fcp);
    m.longTasks = window.__glassTasks.length;
    m.tbt = after.reduce((n, [, d]) => n + Math.max(0, d - 50), 0);
    return m;
  });
  await context.close();
  return m;
}

async function profile() {
  const runs = Number(opt('--runs', '3'));
  const browser = await chromium();
  const result = {};
  for (const path of PATHS) {
    result[path] = {};
    for (const tier of ['lite', 'full']) {
      const samples = [];
      for (let i = 0; i < runs; i += 1) samples.push(await profileOnce(browser, path, tier));
      const pick = (k) => Math.round(median(samples.map((s) => s[k])) * (k === 'cls' ? 10000 : 1)) / (k === 'cls' ? 10000 : 1);
      result[path][tier] = { fcp: pick('fcp'), lcp: pick('lcp'), cls: pick('cls'), longTasks: pick('longTasks'), tbt: pick('tbt') };
      const r = result[path][tier];
      console.log(`${tier.padEnd(4)} FCP ${r.fcp} LCP ${r.lcp} CLS ${r.cls} long ${r.longTasks} TBT ${r.tbt}  ${path}`);
    }
  }
  await browser.close();
  const out = opt('--out');
  if (out) writeFileSync(out, JSON.stringify(result, null, 2) + '\n');
  const base = opt('--compare');
  if (!base) return 0;
  const before = JSON.parse(readFileSync(base, 'utf8'));
  const fails = [];
  for (const [path, now] of Object.entries(result)) {
    const was = before[path]?.lite;
    if (was) {
      for (const k of ['fcp', 'lcp', 'tbt']) {
        // 5 % with a 50 ms floor: TBT of a few ms would otherwise fail on noise.
        if (now.lite[k] > was[k] * 1.05 && now.lite[k] - was[k] > 50) fails.push(`${path} lite ${k} ${was[k]} → ${now.lite[k]}`);
      }
    }
    for (const t of ['lite', 'full']) if (now[t].cls > 0) fails.push(`${path} ${t} CLS ${now[t].cls}`);
    if (now.full.fcp > now.lite.fcp * 1.1) fails.push(`${path} full FCP ${now.full.fcp} > lite ${now.lite.fcp} + 10 %`);
  }
  fails.forEach((f) => console.log('FAIL ' + f));
  console.log(fails.length ? `${fails.length} gate failures` : 'phone-profile gate: pass');
  return fails.length ? 1 : 0;
}

async function shots() {
  const dir = opt('--dir');
  if (!dir) throw new Error('shots needs --dir');
  mkdirSync(dir, { recursive: true });
  const auth = opt('--auth');
  if (auth && !existsSync(auth)) throw new Error(`${auth} not found: run node scripts/glass-login.mjs first`);
  const browser = await chromium();
  for (const [w, h] of [[360, 800], [1440, 900]]) {
    for (const lang of ['en', 'bn']) {
      const context = await browser.newContext({ viewport: { width: w, height: h }, storageState: auth || undefined, reducedMotion: 'reduce' });
      await context.addInitScript((l) => localStorage.setItem('ecomsbd.locale', l), lang);
      const page = await context.newPage();
      for (const path of PATHS) {
        await page.goto(BASE + path, { waitUntil: 'networkidle', timeout: 120_000 });
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(800);
        const file = join(dir, `${slug(path)}-${w}-${lang}.png`);
        await page.screenshot({ path: file, fullPage: true, animations: 'disabled', caret: 'hide' });
        console.log(file);
      }
      await context.close();
    }
  }
  await browser.close();
  return 0;
}

async function diff() {
  const [a, b] = rest;
  if (!a || !b) throw new Error('diff needs <dirA> <dirB>');
  const names = [...new Set([...readdirSync(a), ...readdirSync(b)])].filter((n) => n.endsWith('.png')).sort();
  const browser = await chromium();
  const page = await browser.newPage();
  let bad = 0;
  for (const name of names) {
    if (!existsSync(join(a, name)) || !existsSync(join(b, name))) {
      console.log(`missing  ${name}`);
      bad += 1;
      continue;
    }
    const pa = readFileSync(join(a, name));
    const pb = readFileSync(join(b, name));
    if (pa.equals(pb)) {
      console.log(`same     ${name}`);
      continue;
    }
    const r = await page.evaluate(
      async ([x, y]) => {
        const load = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
        const [ia, ib] = await Promise.all([load(x), load(y)]);
        if (ia.width !== ib.width || ia.height !== ib.height) return { size: `${ia.width}×${ia.height} vs ${ib.width}×${ib.height}` };
        const px = (img) => { const c = document.createElement('canvas'); c.width = img.width; c.height = img.height; const g = c.getContext('2d'); g.drawImage(img, 0, 0); return g.getImageData(0, 0, c.width, c.height).data; };
        const da = px(ia);
        const db = px(ib);
        let n = 0;
        for (let i = 0; i < da.length; i += 4) if (da[i] !== db[i] || da[i + 1] !== db[i + 1] || da[i + 2] !== db[i + 2] || da[i + 3] !== db[i + 3]) n += 1;
        return { n };
      },
      [`data:image/png;base64,${pa.toString('base64')}`, `data:image/png;base64,${pb.toString('base64')}`],
    );
    if (r.size || r.n) {
      bad += 1;
      console.log(`DIFF     ${name} ${r.size ?? `${r.n} px`}`);
    } else console.log(`same     ${name} (pixels)`);
  }
  await browser.close();
  console.log(bad ? `${bad} of ${names.length} differ` : `${names.length} screenshots identical`);
  return bad ? 1 : 0;
}

const run = { profile, shots, diff }[mode];
if (!run) {
  console.error('usage: glass-check.mjs profile|shots|diff …  (see the header of this file)');
  process.exit(2);
}
process.exit(await run());
