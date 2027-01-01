import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join, posix, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { shellBn, shellEn } from '../lib/shell-strings.ts';
import { workstationBn, workstationEn } from '../lib/workstation-strings.ts';

/**
 * Seller final, S7: the Workstation's own words load with the Workstation's layout, not with
 * every app. A word that a page outside it can show must not be among them: it would read as
 * its key there ("orders.status").
 */

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const files = [];
(function walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (['node_modules', 'public', 'tests', 'scripts'].includes(entry.name) || entry.name.startsWith('.')) continue;
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path);
    else if (/\.tsx?$/.test(entry.name)) files.push(relative(ROOT, path).split(sep).join('/'));
  }
})(ROOT);
const source = Object.fromEntries(files.map((file) => [file, readFileSync(join(ROOT, file), 'utf8')]));

function target(from, spec) {
  const base = spec.startsWith('@/') ? spec.slice(2) : spec.startsWith('.') ? posix.join(posix.dirname(from), spec) : null;
  if (base === null) return null;
  const stem = base.replace(/\.tsx?$/, '');
  return [`${stem}.ts`, `${stem}.tsx`, `${stem}/index.ts`, `${stem}/index.tsx`].find((path) => path in source) ?? null;
}
const imports = (file) =>
  [...source[file].replace(/^import type .*$/gm, '').matchAll(/(?:from|import\(|import)\s*['"]([^'"]+)['"]/g)].map((m) => target(file, m[1])).filter(Boolean);

/** Everything a page outside the Workstation can draw. */
function outside() {
  const seen = new Set(files.filter((file) => file.startsWith('app/') && !file.startsWith('app/(app)/(workstation)/')));
  const queue = [...seen];
  while (queue.length) {
    for (const next of imports(queue.pop())) {
      if (seen.has(next)) continue;
      seen.add(next);
      queue.push(next);
    }
  }
  return [...seen];
}

test('no page outside the Workstation uses a word that only the Workstation loads', () => {
  const own = new Set(Object.keys(workstationEn));
  const wrong = [];
  for (const file of outside().filter((path) => path !== 'lib/i18n.ts')) {
    // A dictionary's own lines are not uses.
    const body = source[file].replace(/^\s+['"][A-Za-z][\w-]*\.[\w.-]+['"]:(?:\s*\n\s+)?\s*['"`].*$/gm, '');
    for (const [, key] of body.matchAll(/['"`]([A-Za-z][\w.-]*\.[\w.-]+)['"`]/g)) if (own.has(key)) wrong.push(`${file}: ${key}`);
    for (const [, start] of body.matchAll(/`([A-Za-z][\w-]*\.[^`\n$]*)\$\{/g)) if ([...own].some((key) => key.startsWith(start))) wrong.push(`${file}: ${start}…`);
  }
  assert.deepEqual(wrong, []);
});

test('its layout brings them, in both languages', () => {
  assert.deepEqual(Object.keys(workstationBn).sort(), Object.keys(workstationEn).sort());
  assert.ok(Object.keys(workstationEn).length > 2000);
  assert.match(source['app/(app)/(workstation)/layout.tsx'], /<WorkstationWords>\{children\}<\/WorkstationWords>/);
  assert.match(source['components/WorkstationWords.tsx'], /import '@\/lib\/workstation-register';/);
  // The menu's names show in every app.
  for (const key of ['nav.autopilot', 'nav.procurement', 'nav.campaigns']) assert.ok(shellEn[key] && shellBn[key], key);
});
