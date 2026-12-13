#!/usr/bin/env node
/**
 * Liquid Glass UI (github.com/bilalgursen/liquid-glass, MIT) is vendored, not edited.
 *
 *   node scripts/glass-kit.mjs sync <upstream-repo-dir> <commit>
 *     Copies src/components/liquid-glass/ from a checkout of the kit at <commit> into
 *     components/liquid-glass/, prepends one line, `// @ts-nocheck`, to every .ts/.tsx file
 *     (our tsconfig has noUncheckedIndexedAccess; the kit does not, and its files must stay
 *     byte-for-byte), copies LICENSE, and writes KIT_LOCK.json (commit + sha256 of each
 *     upstream file).
 *   node scripts/glass-kit.mjs verify
 *     Fails if any vendored file differs from its upstream bytes (after that one line),
 *     or if a file was added or removed. Run by tests/glass-kit.test.mjs.
 */
import { createHash } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const KIT = join(ROOT, 'components', 'liquid-glass');
const LOCK = join(KIT, 'KIT_LOCK.json');
const HEADER = '// @ts-nocheck\n';
const sha = (buf) => createHash('sha256').update(buf).digest('hex');
const isCode = (p) => p.endsWith('.ts') || p.endsWith('.tsx');

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

function sync(upstream, commit) {
  if (!upstream || !commit) throw new Error('usage: sync <upstream-repo-dir> <commit>');
  const src = join(upstream, 'src', 'components', 'liquid-glass');
  if (!existsSync(src)) throw new Error(`not a liquid-glass checkout: ${src} missing`);
  rmSync(KIT, { recursive: true, force: true });
  mkdirSync(KIT, { recursive: true });
  const files = {};
  for (const file of walk(src).sort()) {
    const rel = relative(src, file).split('\\').join('/');
    const bytes = readFileSync(file);
    files[rel] = sha(bytes);
    const out = join(KIT, rel);
    mkdirSync(join(out, '..'), { recursive: true });
    writeFileSync(out, isCode(rel) ? Buffer.concat([Buffer.from(HEADER), bytes]) : bytes);
  }
  cpSync(join(upstream, 'LICENSE'), join(KIT, 'LICENSE'));
  writeFileSync(LOCK, JSON.stringify({ source: 'https://github.com/bilalgursen/liquid-glass', commit, files }, null, 2) + '\n');
  console.log(`synced ${Object.keys(files).length} files at ${commit}`);
}

function verify() {
  const lock = JSON.parse(readFileSync(LOCK, 'utf8'));
  const problems = [];
  const present = walk(KIT)
    .map((f) => relative(KIT, f).split('\\').join('/'))
    .filter((rel) => rel !== 'KIT_LOCK.json' && rel !== 'LICENSE');
  for (const rel of present) {
    if (!(rel in lock.files)) { problems.push(`added: ${rel}`); continue; }
    let bytes = readFileSync(join(KIT, rel));
    if (isCode(rel)) {
      if (!bytes.subarray(0, HEADER.length).equals(Buffer.from(HEADER))) { problems.push(`header missing: ${rel}`); continue; }
      bytes = bytes.subarray(HEADER.length);
    }
    if (sha(bytes) !== lock.files[rel]) problems.push(`edited: ${rel}`);
  }
  for (const rel of Object.keys(lock.files)) if (!present.includes(rel)) problems.push(`removed: ${rel}`);
  if (problems.length) {
    console.error(problems.join('\n'));
    process.exit(1);
  }
  console.log(`liquid-glass ${lock.commit}: ${present.length} files match upstream`);
}

const [cmd, ...args] = process.argv.slice(2);
if (cmd === 'sync') sync(...args);
else if (cmd === 'verify') verify();
else { console.error('usage: glass-kit.mjs sync <dir> <commit> | verify'); process.exit(2); }
