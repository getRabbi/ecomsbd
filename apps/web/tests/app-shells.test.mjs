import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { SHELL, SHELL_ROUTES, shellParams, shellRewrites, shellSegment } from '../shell-routes.mjs';

/**
 * STEP 3 (app Worker CPU): workspace detail pages are served from one
 * prerendered shell each, so a visit costs no server render on the Workers
 * Free plan (10 ms CPU per request).
 */

const APP = new URL('../app/(app)/', import.meta.url);
const read = (rel) => readFileSync(new URL(rel, APP), 'utf8');

/** URL path (`/prefix/[param]`) → folder under `(app)`; nested `(group)` folders add no URL segment. */
const FOLDERS = new Map();

/** Every dynamic folder under `(app)`, as `/prefix/[param]`. */
function dynamicRoutes(dir = '', url = '', out = []) {
  for (const entry of readdirSync(new URL(`.${dir}/`, APP), { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const path = `${dir}/${entry.name}`;
    const at = /^\(.+\)$/.test(entry.name) ? url : `${url}/${entry.name}`;
    if (entry.name.startsWith('[')) {
      out.push(at);
      FOLDERS.set(at, path);
    }
    dynamicRoutes(path, at, out);
  }
  return out;
}
dynamicRoutes();

const sourceRegex = (source) => new RegExp(`^${source.replace(/:[a-z]+$/i, '[^/]+')}$`);

test('every dynamic workspace route is a shell, except the two placeholder catch-alls', () => {
  const expected = [
    ...SHELL_ROUTES.map(({ prefix, param }) => `${prefix}/[${param}]`),
    '/creators/[...section]',
    '/studio/[...section]',
  ];
  assert.deepEqual(dynamicRoutes().sort(), expected.sort());
});

test('each shell layout prerenders the placeholder; each page reads the address bar and is keyed by the id', () => {
  for (const { prefix, param } of SHELL_ROUTES) {
    const dir = `.${FOLDERS.get(`${prefix}/[${param}]`)}/`;
    const layout = read(`${dir}layout.tsx`);
    assert.match(layout, /export function generateStaticParams\(\)/, prefix);
    assert.ok(layout.includes(`shellParams('${param}')`), prefix);
    const page = read(`${dir}page.tsx`);
    assert.ok(page.includes(`useShellParam(use(params).${param}, '${prefix}')`), `${prefix}: id from the address bar`);
    // One shell serves every id, so Next no longer remounts the page between ids: the key does.
    assert.ok(page.includes(`key={${param}}`), `${prefix}: keyed by ${param}`);
    assert.ok(!page.includes(`const { ${param} } = use(params)`), `${prefix}: the raw param is the placeholder`);
  }
});

test('every id goes to its own shell, and no rewrite catches another route’s shell', () => {
  const rewrites = shellRewrites();
  assert.equal(rewrites.length, SHELL_ROUTES.length);
  for (const { source, destination } of rewrites) {
    assert.match(destination, new RegExp(`/${SHELL}$`));
    assert.ok(sourceRegex(source).test(destination), `${source} keeps its own shell`);
    assert.ok(sourceRegex(source).test(destination.replace(SHELL, '0b1c2d')), source);
    for (const other of rewrites) {
      if (other === rewrites.find((r) => r.source === source)) continue;
      assert.ok(!sourceRegex(other.source).test(destination), `${other.source} must not catch ${destination}`);
    }
  }
  // After files: static siblings such as /campaigns/new and /procurement/new keep their pages.
  const config = readFileSync(new URL('../next.config.ts', import.meta.url), 'utf8');
  assert.match(config, /afterFiles: shellRewrites\(\)/);
});

test('the id comes from the path under the route’s prefix', () => {
  assert.deepEqual(shellParams('id'), [{ id: SHELL }]);
  assert.equal(shellSegment('/customers/0b1c2d', '/customers'), '0b1c2d');
  assert.equal(shellSegment('/studio/deals/a%20b', '/studio/deals'), 'a b');
  assert.equal(shellSegment('/customers/%E0%A4', '/customers'), '%E0%A4');
  for (const path of ['/customers/_shell', '/customers', '/customers/', '/customersx/1', null, undefined]) {
    assert.equal(shellSegment(path, '/customers'), null, String(path));
  }
});
