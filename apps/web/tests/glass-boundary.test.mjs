// Hard rule: kit code (components/liquid-glass) loads only through components/glass/kit-entry.ts,
// which runtime.ts imports lazily. No page, layout or other component may import the kit.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

const ROOT = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const SKIP = new Set(['components/glass', 'components/liquid-glass']);
const KIT_IMPORT = /(?:from\s*|import\s*\(\s*|import\s+|require\s*\(\s*)['"][^'"]*components\/liquid-glass(?:['"/])/;

function files(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    const rel = relative(ROOT, p).split(sep).join('/');
    if (SKIP.has(rel)) continue;
    if (statSync(p).isDirectory()) files(p, out);
    else if (/\.(m?[jt]sx?|css)$/.test(name)) out.push(p);
  }
  return out;
}

test('only components/glass imports the Liquid Glass kit', () => {
  const offenders = ['app', 'components', 'lib']
    .flatMap((d) => files(join(ROOT, d)))
    .filter((f) => KIT_IMPORT.test(readFileSync(f, 'utf8')))
    .map((f) => relative(ROOT, f));
  assert.deepEqual(offenders, []);
});

test('the boundary check catches a kit import', () => {
  assert.ok(KIT_IMPORT.test("import { GlassButton } from '@/components/liquid-glass';"));
  assert.ok(KIT_IMPORT.test("const k = await import('../components/liquid-glass/glass-button');"));
  assert.ok(!KIT_IMPORT.test("import { useKit } from '@/components/glass/runtime';"));
});
