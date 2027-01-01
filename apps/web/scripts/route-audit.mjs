#!/usr/bin/env node
/**
 * Round 2 F1 (docs/build/FIXES_R2_PROMPT.md, R5): the static route audit.
 *
 *   node --experimental-strip-types scripts/route-audit.mjs           report; exit 1 on a problem
 *   node --experimental-strip-types scripts/route-audit.mjs --write   also write docs/build/ROUTES.md
 *   node --experimental-strip-types scripts/route-audit.mjs --json    the whole result as JSON
 *
 * 1. Collects every internal path the app links to: `lib/nav.ts` (NAV, NETWORK_NAV,
 *    STUDIO_NAV, QUICK_ACTIONS and its other literals), `href=` / `href:` (Link and <a>),
 *    and `router.push` / `router.replace`. Every '/…' string or template literal inside
 *    those expressions counts; `${…}` becomes one dynamic segment; the query is dropped.
 * 2. Resolves each path the way the app host does: `next.config.ts` redirects first
 *    (host rules taken as app.ecomsbd.com), then the `app/` tree (route groups add no
 *    segment; static > [param] > [...catch-all]; the shell rewrites of shell-routes.mjs
 *    serve the same [param] pages, so they need no extra step).
 * 3. Reports: unknown paths, paths that land in a catch-all, and links that leave their
 *    app (R5). A file's app comes from the pages that import it (the import graph);
 *    nav.ts entries take the app of their list. R5's exceptions are in ALLOWED_EXITS.
 *
 * Exported for tests/route-audit.test.mjs: `audit()`.
 */
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const APPS = ['network', 'studio', 'workstation'];

/**
 * R5: a link may leave its app only as the Workstation button, the Home strip or an
 * explicit "Open Workstation" line (and "← Network" back from the Workstation).
 * Key: source file (relative to apps/web) → target app it may reach, with the reason.
 */
const ALLOWED_EXITS = [
  { file: 'components/seller/home/SellerHome.tsx', to: 'workstation', why: 'Home strip "All orders today" (D2)' },
  { file: 'components/seller/money/SellerMoney.tsx', to: 'workstation', why: 'explicit line: COD stays in the Workstation (D8)' },
  { file: 'components/seller/settings/SellerSettings.tsx', to: 'workstation', why: 'one Settings page for both apps (D22): delivery charges and the other tools' },
  { file: 'components/seller/work/Requests.tsx', to: 'workstation', why: 'the order a free sample goes out with' },
  { file: 'components/seller/desk/Tools.tsx', to: 'network', why: 'one Settings page for both apps (D22)' },
  { file: 'lib/nav.ts', to: 'network', why: 'one Settings page for both apps (D22)' },
  { file: 'app/(app)/(seller)/creators/money/page.tsx', to: 'workstation', why: 'explicit line: COD stays in the Workstation (D8)' },
  { file: 'lib/seller-overview.ts', to: 'workstation', why: 'Home "Needs you today": order-page orders are confirmed in the Workstation Inbox' },
  { file: 'lib/seller-home.ts', to: 'workstation', why: 'Home setup step "Connect a courier": courier accounts live only in the Workstation (ledger gap)' },
  { file: 'app/(app)/(seller)/home/page.tsx', to: 'studio', why: 'D1 landing guard: a creator workspace on /home goes to its Studio' },
  { file: 'app/(app)/(workstation)/dashboard/page.tsx', to: 'studio', why: 'D1 landing guard: a creator workspace has no Workstation' },
  { file: 'app/(app)/(studio)/studio/open-shop/page.tsx', to: 'network', why: 'R2: the shop just opened becomes the active workspace' },
];

/** Tables of page paths that are not `href`s: every '/…' literal between `from` and `to`. */
const ROUTE_MAPS = [{ file: 'lib/notifications.ts', from: 'const WEB_ROUTES', to: 'export function hrefFor' }];

/** One line for a page whose file has no doc comment above `export default`. */
const PURPOSE = {
  '/creators/profile': 'A creator profile as a seller sees it',
  '/plans': 'Old address: opens /workstation',
  '/pricing': 'Old address: opens /workstation',
  '/subscription': 'Old address: opens /workstation',
  '/upgrade': 'Old address: opens /workstation',
  '/studio/brands': 'Brands (seller shop profiles) a creator can browse',
  '/automation': 'Automation rules',
  '/automation/new': 'New automation rule',
  '/automation/[id]': 'One automation rule',
  '/campaigns': 'SMS campaigns to customers',
  '/campaigns/new': 'New SMS campaign',
  '/campaigns/[id]': 'One SMS campaign',
  '/customers': 'Customers (CRM)',
  '/customers/[id]': 'One customer',
  '/forecasting': 'Stock forecasting',
  '/forecasting/accuracy': 'Forecast accuracy',
  '/forecasting/cash': 'Cash forecast',
  '/forecasting/item': 'Forecast for one item',
  '/insights': 'Sales and delivery insights',
  '/integrations/[id]': 'One connection',
  '/messaging': 'Customer messaging (SMS)',
  '/procurement': 'Purchase orders',
  '/procurement/new': 'New purchase order',
  '/procurement/[id]': 'One purchase order',
  '/procurement/payables': 'Money owed to suppliers',
  '/procurement/stock': 'Stock received',
  '/procurement/suppliers': 'Suppliers',
  '/reconciliation': 'COD reconciliation',
  '/u/[handle]/media-kit': 'A creator media kit (public)',
  '/bn/u/[handle]/media-kit': 'A creator media kit (public, Bangla)',
  '/account-deletion': 'How to delete an account (public)',
  '/account-deletion/bn': 'How to delete an account (public, Bangla)',
  '/admin': 'Staff: goes to the first page the role may see',
  '/admin/people': 'Staff: who may open the panel, and as what',
  '/admin/access-requests': 'Staff queue: network access requests',
  '/admin/early-access': 'Staff: early access switches',
  '/admin/pricing': 'Staff: the Pricing Book',
  '/admin/payments': 'Staff: TrxID payments to check, and the numbers sellers pay to',
  '/admin/flags': 'Staff: feature flags',
  '/admin/jobs': 'Staff: failed background jobs and billing messages',
  '/admin/support': 'Staff: support cases',
  '/admin/promotions': 'Staff: promotions',
  '/admin/promotions/[id]': 'Staff: one promotion and its numbers',
  '/admin/payments/online': 'Staff: payments made on the EPS page',
  '/admin/promotions/review': 'Staff: offers held for a check',
  '/admin/coupons': 'Staff: codes, and SMS or calls for a shop',
  '/ecomsbd/whatsapp-connect': 'WhatsApp connect landing',
  '/privacy-policy': 'Privacy policy',
  '/privacy-policy/bn': 'Privacy policy (Bangla)',
  '/terms': 'Terms',
  '/terms/bn': 'Terms (Bangla)',
};

// ---------------------------------------------------------------- files

function walk(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name === 'liquid-glass') continue;
      walk(p, out);
    } else if (/\.(tsx?|mjs)$/.test(entry.name) && !/\.d\.ts$/.test(entry.name)) {
      out.push(p);
    }
  }
  return out;
}

const rel = (p) => relative(WEB, p).replaceAll('\\', '/');

/** The app a route file belongs to, from its folder. */
function appOfRouteFile(file) {
  const f = rel(file);
  if (f.includes('/(seller)/')) return 'network';
  if (f.includes('/(studio)/')) return 'studio';
  if (f.includes('/(workstation)/')) return 'workstation';
  if (f.includes('/(shared)/')) return 'shared';
  if (f === 'app/(app)/layout.tsx') return 'any';
  if (f.startsWith('app/admin/')) return 'admin';
  if (f.startsWith('app/sign-in/') || f.startsWith('app/reset-password/')) return 'auth';
  return 'public';
}

// ---------------------------------------------------------------- routes

/** Every page / route handler of the app host: { segments, url, file, app }. */
function routeTable() {
  const routes = [];
  for (const file of walk(join(WEB, 'app'))) {
    const name = file.split(/[\\/]/).pop();
    if (name !== 'page.tsx' && name !== 'route.ts') continue;
    const parts = rel(dirname(file)).split('/').slice(1);
    const segments = parts.filter((s) => !/^\(.+\)$/.test(s));
    routes.push({ segments, url: '/' + segments.join('/'), file: rel(file), app: appOfRouteFile(file), handler: name === 'route.ts' });
  }
  return routes;
}

const kindOf = (seg) => (/^\[\[\.\.\..+\]\]$/.test(seg) ? 'optional-catch' : /^\[\.\.\..+\]$/.test(seg) ? 'catch' : /^\[.+\]$/.test(seg) ? 'param' : 'static');

/** Score a match (higher = more specific) or -1. `:dyn` in the path is an unknown value. */
function matchRoute(route, segs) {
  let score = 0;
  for (let i = 0; i < route.segments.length; i += 1) {
    const r = route.segments[i];
    const k = kindOf(r);
    if (k === 'catch' || k === 'optional-catch') {
      const rest = segs.length - i;
      if (k === 'catch' && rest < 1) return -1;
      return score + 1;
    }
    const s = segs[i];
    if (s === undefined) return -1;
    if (k === 'static') {
      if (s !== r) return -1;
      score += 100;
    } else {
      score += 10;
    }
  }
  return segs.length === route.segments.length ? score + 1000 : -1;
}

function resolveRoute(routes, path) {
  const segs = path.split('/').filter(Boolean);
  let best = null;
  let bestScore = -1;
  for (const route of routes) {
    const score = matchRoute(route, segs);
    if (score > bestScore) {
      best = route;
      bestScore = score;
    }
  }
  return best;
}

// ---------------------------------------------------------------- redirects

/** `/a/:b` and `/a/:b*` sources of next.config.ts as a RegExp. */
function sourceRegExp(source) {
  const body = source
    .split('/')
    .map((seg) => {
      if (/^:\w+\*$/.test(seg)) return '(?:/.*)?';
      if (/^:\w+$/.test(seg)) return '/[^/]+';
      return seg ? '/' + seg.replace(/[.+?^${}()|[\]\\]/g, '\\$&') : '';
    })
    .join('');
  return new RegExp(`^${body || '/'}$`);
}

async function redirectTable() {
  const mod = await import(pathToFileURL(join(WEB, 'next.config.ts')).href);
  const config = mod.default;
  const list = (await config.redirects?.()) ?? [];
  return list.map((r) => ({ ...r, re: sourceRegExp(r.source) }));
}

// ---------------------------------------------------------------- links

/** The balanced expression starting at `open` (`{` or `(`), without the brackets. */
function balanced(text, open) {
  const close = text[open] === '{' ? '}' : ')';
  const start = text[open];
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    const c = text[i];
    if (c === '`' || c === "'" || c === '"') {
      i = skipString(text, i);
      continue;
    }
    if (c === start) depth += 1;
    else if (c === close) {
      depth -= 1;
      if (depth === 0) return text.slice(open + 1, i);
    }
  }
  return '';
}

/** Index of the closing quote of the string or template literal opening at `i`. */
function skipString(text, i) {
  const q = text[i];
  for (let j = i + 1; j < text.length; j += 1) {
    const c = text[j];
    if (c === '\\') j += 1;
    else if (q === '`' && c === '$' && text[j + 1] === '{') j = skipBraces(text, j + 1);
    else if (c === q) return j;
  }
  return text.length;
}

/** Index of the `}` that closes the `{` at `open`. */
function skipBraces(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    const c = text[i];
    if (c === '`' || c === "'" || c === '"') i = skipString(text, i);
    else if (c === '{') depth += 1;
    else if (c === '}' && --depth === 0) return i;
  }
  return text.length;
}

/** '/…' paths in an expression: quoted strings and template literals (`${…}` → ':dyn'). */
function pathsIn(expr) {
  const out = [];
  const re = /(['"])(\/[^'"\s]*)\1|`(\/[^`]*)`/g;
  for (const m of expr.matchAll(re)) {
    let p = m[2] ?? m[3];
    p = p.replace(/\$\{[^}]*\}/g, ':dyn');
    out.push(p);
  }
  return out;
}

/** Normalise: drop query and hash; `:dyn` stays a segment; `/x:dyn` (prefix+value) → `/x`. */
function clean(path) {
  let p = path.split(/[?#]/)[0];
  if (p.length > 1) p = p.replace(/\/+$/, '');
  return p || '/';
}

function lineOf(text, index) {
  return text.slice(0, index).split('\n').length;
}

/** Every link in one source file: { path, raw, line, via }. */
function linksIn(file, text) {
  const links = [];
  // The staff panel's pages name each other without their address: `href('/payments')`.
  const panel = /^(app|components)\/admin\//.test(rel(file)) ? '/admin' : '';
  const add = (expr, index, via) => {
    for (const found of pathsIn(expr)) {
      if (found.startsWith('//')) continue;
      const raw = panel + found;
      links.push({ path: clean(raw), raw, line: lineOf(text, index), via });
    }
  };
  for (const m of text.matchAll(/\bhref=(\{|"|')/g)) {
    const i = m.index + m[0].length - 1;
    if (m[1] === '{') add(balanced(text, i), m.index, 'href');
    else add(text.slice(i, text.indexOf(m[1], i + 1) + 1), m.index, 'href');
  }
  for (const m of text.matchAll(/\bhref:\s*/g)) {
    const end = text.slice(m.index).search(/,\s*(\w+:|\}|\n)|\n/);
    add(text.slice(m.index + m[0].length, m.index + (end < 0 ? 200 : end)), m.index, 'href');
  }
  for (const m of text.matchAll(/\brouter\.(push|replace)\(/g)) {
    add(balanced(text, m.index + m[0].length - 1), m.index, `router.${m[1]}`);
  }
  if (rel(file) === 'lib/nav.ts') {
    for (const m of text.matchAll(/return\s+(['"`])(\/[^'"`]*)\1/g)) add(m[0], m.index, 'nav return');
  }
  for (const map of ROUTE_MAPS.filter((m) => m.file === rel(file))) {
    const from = text.indexOf(map.from);
    const to = text.indexOf(map.to, from);
    if (from < 0 || to < 0) throw new Error(`route map ${map.file}: ${map.from} … ${map.to} not found`);
    add(text.slice(from, to), from, 'route map');
  }
  return links;
}

/** nav.ts: which list a line belongs to → the app of its links. */
function navListApps(text) {
  const marks = [...text.matchAll(/export const (\w+)/g)].map((m) => ({ name: m[1], line: lineOf(text, m.index) }));
  const appOfList = { NAV: 'workstation', QUICK_ACTIONS: 'workstation', NETWORK_NAV: 'network', STUDIO_NAV: 'studio' };
  return (line) => {
    let current = null;
    for (const mark of marks) if (mark.line <= line) current = mark.name;
    return appOfList[current] ?? null;
  };
}

// ---------------------------------------------------------------- import graph

function resolveImport(fromFile, spec) {
  let base;
  if (spec.startsWith('@/')) base = join(WEB, spec.slice(2));
  else if (spec.startsWith('.')) base = resolve(dirname(fromFile), spec);
  else return null;
  for (const ext of ['', '.tsx', '.ts', '.mjs', '/index.tsx', '/index.ts']) {
    const p = base + ext;
    if (existsSync(p) && statSync(p).isFile()) return p;
  }
  return null;
}

function importsOf(file, text) {
  const out = [];
  for (const m of text.matchAll(/(?:from\s+|import\s*\(\s*|import\s+)(['"])([^'"]+)\1/g)) {
    const target = resolveImport(file, m[2]);
    if (target) out.push(target);
  }
  return out;
}

/** file → Set of apps (network/studio/workstation/shared/…) whose route files import it. */
function appsByFile(files, texts) {
  const apps = new Map(files.map((f) => [f, new Set()]));
  const graph = new Map(files.map((f) => [f, importsOf(f, texts.get(f))]));
  for (const file of files) {
    const name = file.split(/[\\/]/).pop();
    if (!rel(file).startsWith('app/') || !/^(page|layout|route|template)\.tsx?$/.test(name)) continue;
    const app = appOfRouteFile(file);
    const seen = new Set();
    const stack = [file];
    while (stack.length) {
      const f = stack.pop();
      if (seen.has(f)) continue;
      seen.add(f);
      apps.get(f)?.add(app);
      for (const next of graph.get(f) ?? []) stack.push(next);
    }
  }
  return apps;
}

// ---------------------------------------------------------------- audit

const SKIP_PREFIXES = ['/api/', '/_next/', '/v1/'];

export async function audit() {
  const routes = routeTable();
  const redirects = await redirectTable();
  const files = [...walk(join(WEB, 'app')), ...walk(join(WEB, 'components')), ...walk(join(WEB, 'lib'))].filter(
    (f) => !/\.site\.tsx?$/.test(f),
  );
  const texts = new Map(files.map((f) => [f, readFileSync(f, 'utf8')]));
  const appSets = appsByFile(files, texts);

  const unknown = [];
  const catchAll = [];
  const leaves = [];
  const mixed = [];
  const seen = new Map();

  for (const file of files) {
    const text = texts.get(file);
    const navApp = rel(file) === 'lib/nav.ts' ? navListApps(text) : null;
    for (const link of linksIn(file, text)) {
      if (SKIP_PREFIXES.some((p) => link.path.startsWith(p))) continue;
      const where = `${rel(file)}:${link.line}`;
      if (link.path.startsWith('/@')) {
        // Creator storefronts (`/@handle`): static site pages, only drawn by site components.
        seen.set(link.path, { path: link.path, app: 'site', file: 'ecomsbd.com', redirect: null });
        continue;
      }
      let target = link.path;
      let redirect = null;
      const hit = redirects.find((r) => r.re.test(target));
      if (hit) {
        redirect = hit.destination;
        if (/^https?:/.test(hit.destination)) {
          seen.set(link.path, { path: link.path, app: 'site', file: hit.destination, redirect });
          continue;
        }
        target = clean(hit.destination.replace(/:\w+\*?/g, ':dyn'));
      }
      const route = resolveRoute(routes, target);
      if (!route) {
        unknown.push({ where, path: link.raw });
        continue;
      }
      seen.set(link.path, { path: link.path, app: route.app, file: route.file, redirect });
      if (route.segments.some((s) => kindOf(s) === 'catch' || kindOf(s) === 'optional-catch')) {
        catchAll.push({ where, path: link.raw, page: route.file });
      }
      if (!APPS.includes(route.app)) continue;
      const fromNav = navApp?.(link.line);
      const from = fromNav ? new Set([fromNav]) : new Set([...(appSets.get(file) ?? [])].filter((a) => APPS.includes(a) || a === 'any'));
      if (from.has('any')) for (const a of APPS) from.add(a);
      if (from.size === 0 || from.has(route.app)) {
        if (from.size > 1 && !fromNav) mixed.push({ where, path: link.raw, to: route.app, from: [...from].sort() });
        continue;
      }
      const allowed = ALLOWED_EXITS.find((a) => a.file === rel(file) && a.to === route.app);
      if (!allowed) leaves.push({ where, path: link.raw, from: [...from].sort(), to: route.app });
    }
  }
  return { routes, redirects, unknown, catchAll, leaves, mixed, linked: seen };
}

// ---------------------------------------------------------------- ROUTES.md

function purposeOf(route) {
  if (PURPOSE[route.url]) return PURPOSE[route.url];
  const text = readFileSync(join(WEB, route.file), 'utf8');
  const m = text.match(/\/\*\*([\s\S]*?)\*\/\s*export (?:default|async function GET|function GET)/);
  if (!m) return route.handler ? 'Route handler' : '';
  const doc = m[1]
    .split('\n')
    .map((l) => l.replace(/^\s*\* ?/, '').trim())
    .filter((l) => l && !l.startsWith('@'))
    .join(' ');
  const first = doc.split(/(?<=\.)\s/)[0].replace(/\.$/, '');
  return first.length > 140 ? first.slice(0, 137) + '…' : first;
}

function routesMarkdown(result) {
  const order = ['network', 'studio', 'workstation', 'shared', 'auth', 'admin', 'public'];
  const rows = [...result.routes].sort(
    (a, b) => order.indexOf(a.app) - order.indexOf(b.app) || a.url.localeCompare(b.url),
  );
  const lines = [
    '# Routes of the app host (app.ecomsbd.com)',
    '',
    'Written by `node --experimental-strip-types scripts/route-audit.mjs --write` (apps/web). Do not edit by hand.',
    'App: network = seller (Network shell), studio = Creator Studio, workstation = the seller Workstation,',
    'shared = opens in the shell you came from, auth/admin/public = no app shell.',
    '',
    '| Path | App | Page | Purpose |',
    '| --- | --- | --- | --- |',
    ...rows.map((r) => `| \`${r.url}\` | ${r.app} | \`${r.file.replace(/^app\//, '')}\` | ${purposeOf(r).replaceAll('|', '\\|')} |`),
    '',
    '## Redirects (next.config.ts, before the file system)',
    '',
    '| From | To |',
    '| --- | --- |',
    ...result.redirects.map((r) => `| \`${r.source}\` | \`${r.destination}\`${r.has ? ' (app host)' : ''} |`),
    '',
  ];
  return lines.join('\n');
}

// ---------------------------------------------------------------- CLI

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const result = await audit();
  if (process.argv.includes('--json')) {
    console.log(JSON.stringify({ ...result, linked: [...result.linked.values()], redirects: result.redirects.map(({ re, ...r }) => r) }, null, 2));
  } else {
    const show = (title, list, fmt) => {
      console.log(`\n${title}: ${list.length}`);
      for (const item of list) console.log('  ' + fmt(item));
    };
    console.log(`routes ${result.routes.length}, redirects ${result.redirects.length}, linked paths ${result.linked.size}`);
    show('UNKNOWN paths', result.unknown, (x) => `${x.path}  ← ${x.where}`);
    show('CATCH-ALL landings', result.catchAll, (x) => `${x.path}  ← ${x.where}  (${x.page})`);
    show('LEAVES its app (R5)', result.leaves, (x) => `${x.path}  ${x.from.join('+')} → ${x.to}  ← ${x.where}`);
    if (process.argv.includes('--mixed')) show('shared files linking into one app (check by hand)', result.mixed, (x) => `${x.path}  [${x.from.join('+')}] → ${x.to}  ← ${x.where}`);
  }
  if (process.argv.includes('--write')) {
    writeFileSync(join(WEB, '..', '..', 'docs', 'build', 'ROUTES.md'), routesMarkdown(result));
    console.log('\nwrote docs/build/ROUTES.md');
  }
  const problems = result.unknown.length + result.catchAll.length + result.leaves.length;
  process.exitCode = problems ? 1 : 0;
}
