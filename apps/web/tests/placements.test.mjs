import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { FORMAT_CODES } from '../lib/channel.ts';
import { briefOf, emptyWizard } from '../lib/hire-work.ts';
import {
  exposureShare, hirePlacement, placementCopy, placementLine, PLACEMENT_FORMATS, PLACEMENTS, POSITIONS, readPlacement,
  SCENES, secondsLine, withPlacement,
} from '../lib/placements.ts';

/** Fees program P1: every ad format has a drawn scene and words for the seller. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const backend = (path) => read(`../../backend/app/${path}`);

/** `formats.yaml`, one object per `- code:` block (its lists are all inline). */
function formats() {
  return backend('hires/formats.yaml').split(/^ {2}- code: /m).slice(1).map((block) => {
    const list = (key) => new RegExp(`^ {4}${key}: \\[(.*)\\]`, 'm').exec(block)?.[1].split(',').map((x) => x.trim()).filter(Boolean) ?? [];
    const min = /^ {4}min_on_screen_seconds: (\d+)/m.exec(block);
    const range = list('segment_seconds').map(Number);
    return {
      code: /^\w+/.exec(block)[0],
      platforms: list('platforms'),
      positions: list('positions'),
      seconds: range.length ? range : min ? [Number(min[1]), null] : null,
    };
  });
}

test('every format of formats.yaml has a scene, its platforms, positions and seconds', () => {
  const rows = formats();
  assert.equal(rows.length, 14);
  assert.deepEqual(PLACEMENT_FORMATS, rows.map((row) => row.code));
  assert.deepEqual([...PLACEMENT_FORMATS].sort(), [...FORMAT_CODES].sort());
  for (const { code, ...rules } of rows) {
    const { platforms, positions, seconds } = PLACEMENTS[code];
    assert.deepEqual({ platforms: [...platforms], positions: [...positions], seconds }, rules, code);
  }
  assert.deepEqual(new Set(Object.values(PLACEMENTS).map((p) => p.scene)), new Set(SCENES));
});

test('the exposure shares are the ones the prediction uses', () => {
  const table = /EXPOSURE: dict\[str, float \| None\] = \{([\s\S]*?)\n\}/.exec(backend('discovery/hire/predict.py'))[1];
  const rows = [...table.matchAll(/"(\w+)": ([\d.]+|None)/g)].map((m) => [m[1], m[2] === 'None' ? null : Number(m[2])]);
  assert.deepEqual(Object.fromEntries(rows), Object.fromEntries(PLACEMENT_FORMATS.map((code) => [code, PLACEMENTS[code].exposure])));
  assert.equal(exposureShare('MIDROLL_SEGMENT'), 60);
  assert.equal(exposureShare('DEDICATED_VIDEO'), null);
  assert.equal(exposureShare('UGC_ASSET'), null);
});

test('every scene has a name and one line, in English and Bangla', () => {
  for (const scene of SCENES) {
    for (const locale of ['en', 'bn']) {
      const { name, body } = placementCopy[locale].scenes[scene];
      assert.ok(name && body, `${locale} ${scene}`);
      assert.ok(body.length <= 90, `${locale} ${scene}: one line`);
      if (locale === 'bn') assert.match(body, /[ঀ-৿]/, scene);
    }
  }
  const keys = (value) => (typeof value === 'object' ? Object.keys(value).flatMap((k) => [k, ...keys(value[k])]) : []);
  assert.deepEqual(keys(placementCopy.bn), keys(placementCopy.en));
  assert.equal(secondsLine('MIDROLL_SEGMENT', 'en'), '20–90 seconds on screen');
  assert.equal(secondsLine('OVERLAY_CORNER', 'bn'), 'স্ক্রিনে কমপক্ষে ৩০ সেকেন্ড');
  assert.equal(secondsLine('BUNDLE', 'en'), null);
});

test('an agreed placement reads back from the brief, in either language', () => {
  for (const locale of ['en', 'bn']) {
    for (const format of PLACEMENT_FORMATS) {
      for (const position of [null, ...PLACEMENTS[format].positions]) {
        const brief = withPlacement('Show the price.\nBe honest.', format, position, locale);
        assert.deepEqual(readPlacement([brief]), { format, position }, brief);
      }
    }
  }
  assert.equal(placementLine('MIDROLL_SEGMENT', 'MIDDLE', 'en'), 'Ad placement: Product segment inside a video · Middle');
  // A position only counts for a format that has one, and free text names nothing.
  assert.equal(placementLine('END_CARD', 'END', 'en'), 'Ad placement: End card');
  assert.equal(withPlacement(' Just the brief ', '', '', 'en'), 'Just the brief');
  assert.equal(readPlacement(['Ad placement: somewhere nice', 'Middle', null, 7]), null);
  assert.equal(POSITIONS.length, 3);
});

test('the wizard sends the position as the first message and the hire draws it', () => {
  const state = { ...emptyWizard('2027-03-01'), format: 'MIDROLL_SEGMENT', keyMessages: 'Say the price' };
  assert.deepEqual(briefOf(state, 'en').key_messages, ['Say the price']);
  const brief = briefOf({ ...state, position: 'END' }, 'en');
  assert.deepEqual(brief.key_messages, ['Ad placement: Product segment inside a video · Near the end', 'Say the price']);
  assert.deepEqual(hirePlacement('MIDROLL_SEGMENT', brief), { format: 'MIDROLL_SEGMENT', position: 'END' });
  assert.deepEqual(hirePlacement('END_CARD', {}), { format: 'END_CARD', position: null });
  assert.equal(hirePlacement('SOMETHING_NEW', brief), null);
  const full = briefOf({ ...state, position: 'END', keyMessages: 'x\n'.repeat(12) }, 'en');
  assert.equal(full.key_messages.length, 10, 'the API takes ten messages');
});

test('/sell shows every format; /earn and /how-it-works keep the six overlays', () => {
  const pages = read('components/site/RolePages.tsx');
  const sell = pages.slice(pages.indexOf('export async function SellPage'), pages.indexOf('function earnFaq'));
  assert.match(sell, /<Bento [^>]*\/>\s*<PlacementStage locale=\{locale\} config=\{config\} seller \/>/);
  assert.equal((pages.match(/<PlacementStage /g) ?? []).length, 3);
  for (const path of ['sell', 'bn/sell']) assert.match(read(`app/(site)/${path}/page.site.tsx`), /SellPage/, path);
  const stage = read('components/site/PlacementStage.tsx');
  assert.match(stage, /scenes=\{seller \? SCENES : OVERLAYS\}/);
  const frame = read('components/site/PlacementFrame.tsx');
  for (const scene of SCENES) assert.match(frame, new RegExp(`case '${scene}':`), scene);
});

test('the frame is flat, still under reduced motion, and light for the pages that show it', () => {
  const css = read('components/site/placement.module.css');
  assert.doesNotMatch(css, /backdrop-filter|filter:/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{\s*\.overlay,\s*\.frame \{\s*animation: none;/);
  for (const file of ['Placements.tsx', 'PlacementFrame.tsx']) {
    const source = read(`components/site/${file}`);
    assert.match(source, /import type \{[^}]*\} from '@\/lib\/placements'/, `${file}: one language reaches the public page`);
    assert.doesNotMatch(source, /site\.module\.css'|liquid-glass/, file);
  }
  const explore = read('app/(app)/(seller)/creators/explore/page.tsx');
  assert.match(explore, /dynamic\(\s*\(\) => import\('@\/components\/hire\/AdPlacementGuide'\)/);
});

test('the wizard, the offer, the offer card and the hire page show the frame', () => {
  assert.match(read('app/(app)/(seller)/creators/campaigns/new/page.tsx'), /<AdPlacement format=\{state\.format\}[^>]* facts>/);
  assert.match(read('components/hire/HireDetail.tsx'), /<AdPlacement \{\.\.\.placement\} \/>/);
  assert.equal((read('components/market/SponsoredCard.tsx').match(/<AdPlacement /g) ?? []).length, 2);
});
