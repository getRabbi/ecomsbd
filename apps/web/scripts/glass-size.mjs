/**
 * First-load JS and CSS per prerendered page (glass program baseline/gate).
 *
 *   node scripts/glass-size.mjs [--out size.json] [--compare base.json] [--js-max 0] [--css-max 4]
 *
 * Reads every prerendered page in .next/server/app/**\/*.html (run `next build` first),
 * collects the chunks the HTML loads before the page is interactive (<script src>,
 * <link rel=preload|modulepreload as=script>, <link rel=stylesheet>) and sums the gzip size
 * of each file in .next/static. Sizes are KiB (gzip -9 via zlib, the same on every machine).
 *
 * With --compare, prints the per-page delta against an earlier --out file and exits 1 when
 * any page grows more than --js-max / --css-max KiB (defaults 0 and 4: the glass-phase gate).
 */
import { readdirSync, readFileSync, writeFileSync, existsSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { gzipSync } from 'node:zlib';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] !== undefined ? args[i + 1] : fallback;
};

const ROOT = process.cwd();
const APP = join(ROOT, '.next', 'server', 'app');
const NEXT = join(ROOT, '.next');
if (!existsSync(APP)) {
  console.error('No .next/server/app: run `next build` in apps/web first.');
  process.exit(2);
}

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else if (name.endsWith('.html')) out.push(p);
  }
  return out;
}

const gz = new Map();
function gzipKiB(urlPath) {
  if (!gz.has(urlPath)) {
    const file = join(NEXT, urlPath.replace(/^\/_next\//, '').split('?')[0]);
    gz.set(urlPath, existsSync(file) ? gzipSync(readFileSync(file), { level: 9 }).length / 1024 : 0);
  }
  return gz.get(urlPath);
}

const TAG = /<(script|link)\b[^>]*>/g;
const ATTR = (tag, name) => new RegExp(`\\b${name}="([^"]*)"`).exec(tag)?.[1];

const pages = {};
for (const file of walk(APP).sort()) {
  const html = readFileSync(file, 'utf8');
  const js = new Set();
  const css = new Set();
  for (const [tag, kind] of html.matchAll(TAG)) {
    if (kind === 'script') {
      const src = ATTR(tag, 'src');
      if (src?.startsWith('/_next/static/')) js.add(src);
      continue;
    }
    const rel = ATTR(tag, 'rel');
    const href = ATTR(tag, 'href');
    if (!href?.startsWith('/_next/static/')) continue;
    if (rel === 'stylesheet') css.add(href);
    else if ((rel === 'preload' || rel === 'modulepreload') && ATTR(tag, 'as') !== 'style' && href.endsWith('.js')) js.add(href);
  }
  const route = '/' + relative(APP, file).split(sep).join('/').replace(/\.html$/, '').replace(/\([^/)]+\)\//g, '').replace(/(^|\/)index$/, '');
  const sum = (set) => Math.round([...set].reduce((n, u) => n + gzipKiB(u), 0) * 100) / 100;
  pages[route] = { js: sum(js), css: sum(css) };
}

const out = opt('--out');
if (out) writeFileSync(out, JSON.stringify(pages, null, 2) + '\n');

const base = opt('--compare');
if (!base) {
  for (const [route, s] of Object.entries(pages)) console.log(`${s.js.toFixed(2).padStart(8)} JS ${s.css.toFixed(2).padStart(7)} CSS  ${route}`);
  console.log(`${Object.keys(pages).length} pages (KiB gzip)`);
  process.exit(0);
}

const before = JSON.parse(readFileSync(base, 'utf8'));
const jsMax = Number(opt('--js-max', '0'));
const cssMax = Number(opt('--css-max', '4'));
let over = 0;
let changed = 0;
for (const route of new Set([...Object.keys(before), ...Object.keys(pages)])) {
  const a = before[route];
  const b = pages[route];
  if (!a || !b) {
    console.log(`${a ? 'gone' : 'new '}  ${route}`);
    continue;
  }
  const dj = Math.round((b.js - a.js) * 100) / 100;
  const dc = Math.round((b.css - a.css) * 100) / 100;
  if (dj === 0 && dc === 0) continue;
  changed += 1;
  const bad = dj > jsMax || dc > cssMax;
  if (bad) over += 1;
  console.log(`${bad ? 'OVER' : 'ok  '}  JS ${dj >= 0 ? '+' : ''}${dj.toFixed(2)}  CSS ${dc >= 0 ? '+' : ''}${dc.toFixed(2)}  ${route}`);
}
console.log(`${Object.keys(pages).length} pages, ${changed} changed, ${over} over the gate (JS +${jsMax}, CSS +${cssMax} KiB)`);
process.exit(over ? 1 : 0);
