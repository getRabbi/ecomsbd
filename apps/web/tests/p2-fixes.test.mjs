import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { setBanglaLang } from '../scripts/site-build.mjs';

/** Speed run 2 (2026-12-16): the eight P2 items left by the S-6 QA sweep. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('P2 #1: the flow cards move in without dimming their text', () => {
  const css = read('components/site/site.module.css');
  const keyframes = css.slice(css.indexOf('@keyframes flowLight'), css.indexOf('/* ------', css.indexOf('@keyframes flowLight')));
  assert.doesNotMatch(keyframes, /opacity/);
  assert.match(keyframes, /transform: translateY\(18px\)/);
});

test('P2 #3: Deals and My deals show a placeholder, not a blank area, while loading', () => {
  assert.match(read('app/(app)/(seller)/creators/deals/page.tsx'), /listings\.loading \? \(\s*<Card>\s*<LoadingBlock/);
  // My deals are a tab of My work now: a place of the same height until the list answers.
  const work = read('components/studio/WorkPage.tsx');
  assert.match(work, /answers\.some\(waits\)\) return <Holding/);
  assert.match(work, /<Tab answers=\{\[contracts\]\}/);
});

test('P2 #4: a creator profile without a handle keeps its heading and a way on', () => {
  const page = read('app/(app)/(seller)/creators/profile/page.tsx');
  const empty = page.slice(page.indexOf('if (!handle) {'), page.indexOf('const creator = answer.data;'));
  assert.match(empty, /<PageHeader title=\{t\('nav\.exploreCreators'\)\} \/>/);
  assert.match(empty, /href="\/creators\/explore"/);
});

test('P2 #6: Autopilot and Voice ask their API only when /me says the shop has it', () => {
  const autopilot = read('app/(app)/(workstation)/settings/autopilot/page.tsx');
  assert.match(autopilot, /const available = shop\.me\?\.autopilot_available !== false;/);
  assert.match(autopilot, /useApi<AutopilotStatus>\(canEdit && available \? '\/autopilot' : null\)/);
  const voice = read('app/(app)/(workstation)/settings/voice/page.tsx');
  assert.match(voice, /const available = shop\.me\?\.voice_available !== false;/);
  assert.match(voice, /useApi<IntroStatus>\(canEdit && available \? '\/voice\/intro' : null\)/);
  assert.match(read('lib/me.ts'), /voice_available\?: boolean;/);
});

test('P2 #7: Bangla site pages say lang="bn" on <html>, English ones stay "en"', () => {
  const out = mkdtempSync(join(tmpdir(), 'site-lang-'));
  try {
    mkdirSync(join(out, 'bn', 'deals'), { recursive: true });
    const page = (lang) => `<!DOCTYPE html><html lang="${lang}"><head></head><body>x</body></html>`;
    writeFileSync(join(out, 'bn.html'), page('en'));
    writeFileSync(join(out, 'bn', 'deals.html'), page('en'));
    writeFileSync(join(out, 'bn', 'deals.txt'), 'lang="en"');
    writeFileSync(join(out, 'terms.html'), page('en'));
    assert.equal(setBanglaLang(out), 2);
    assert.match(readFileSync(join(out, 'bn.html'), 'utf8'), /<html lang="bn">/);
    assert.match(readFileSync(join(out, 'bn', 'deals.html'), 'utf8'), /<html lang="bn">/);
    assert.equal(readFileSync(join(out, 'bn', 'deals.txt'), 'utf8'), 'lang="en"');
    assert.match(readFileSync(join(out, 'terms.html'), 'utf8'), /<html lang="en">/);
    assert.equal(setBanglaLang(out), 0);
  } finally {
    rmSync(out, { recursive: true, force: true });
  }
  assert.match(read('components/site/beacon.tsx'), /document\.documentElement\.lang = locale;/);
});

test('P2 #8: Workstation settings pages draw a skeleton, not "Loading…"', () => {
  for (const name of ['delivery', 'extension', 'features', 'sms', 'risk-provider', 'autopilot', 'voice']) {
    const page = read(`app/(app)/(workstation)/settings/${name}/page.tsx`);
    assert.doesNotMatch(page, /<p className="card__hint">\{t\('common\.loading'\)\}<\/p>/, name);
    assert.match(page, /<LoadingBlock rows=\{3\} \/>/, name);
  }
});

test('a refused action says so and comes into view; a page part that did not load can be retried', () => {
  const ui = read('components/ui.tsx');
  assert.match(ui, /const refused = !onRetry;/);
  assert.match(ui, /t\(refused \? 'common\.notDone' : 'common\.couldNotLoad'\)/);
  assert.match(ui, /scrollIntoView\(\{ block: 'center' \}\)/);
  // A load error without onRetry would claim that something the person did failed.
  const bare = [];
  for (const file of readdirSync(new URL('../app/', import.meta.url), { recursive: true })) {
    if (!file.endsWith('.tsx')) continue;
    for (const [tag] of read(`app/${file}`).matchAll(/<ErrorState error=\{[^}]*\w\.error\b[^}]*\} \/>/g)) bare.push(`${file}: ${tag}`);
  }
  assert.deepEqual(bare, []);
});
