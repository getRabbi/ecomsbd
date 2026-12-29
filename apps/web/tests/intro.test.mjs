import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

import { copy, fill } from '../lib/network.ts';
import { marketV2Bn, marketV2En } from '../lib/market-v2-strings.ts';

const real = createRequire(import.meta.url);
const ts = real('typescript');
const { createElement } = real('react');
const { renderToStaticMarkup } = real('react-dom/server');
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

/** A file of the app with some of its imports replaced. */
function load(file, stubs = {}) {
  const { outputText } = ts.transpileModule(src(file), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  });
  const out = {};
  new Function('require', 'exports', outputText)((name) => stubs[name] ?? (name.endsWith('.css') || name.endsWith('-register') ? {} : real(name)), out);
  return out;
}

class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    Object.assign(this, { status, code });
  }
}

/** What a browser would send to the API and to storage. */
function videoLib(calls = []) {
  const api = {
    post: async (path, body) => {
      calls.push([path, body]);
      return path.endsWith('/confirm') ? { done: true } : { upload_id: 'u1', url: 'https://bucket.test/put', headers: { 'Content-Type': 'video/mp4' } };
    },
  };
  return load('lib/video.ts', { './api': { api } });
}

const fixture = (name) => readFileSync(new URL(`fixtures/${name}.mp4`, import.meta.url));
const bytes = async (blob) => Buffer.from(await blob.arrayBuffer());

/** The boxes of an MP4: [path, start, size]. */
function boxes(data, at = 0, end = data.length, path = '') {
  const out = [];
  while (at + 8 <= end) {
    const size = data.readUInt32BE(at);
    const kind = data.toString('latin1', at + 4, at + 8);
    if (size < 8) break;
    out.push([`${path}/${kind}`, at, size]);
    if (kind === 'moov' || kind === 'trak') out.push(...boxes(data, at + 8, at + size, `${path}/${kind}`));
    at += size;
  }
  return out;
}

for (const name of ['place-last', 'place-first']) {
  test(`${name}: a real video loses where it was filmed and nothing else`, async () => {
    const before = fixture(name);
    assert.ok(before.includes('+00.0000+000.0000/') && before.includes('Filmed here') && before.includes('loci'));
    const { withoutPlace } = videoLib();
    const blob = await withoutPlace(new Blob([before], { type: 'video/mp4' }));
    const after = await bytes(blob);
    assert.equal(blob.type, 'video/mp4');
    assert.equal(after.length, before.length);
    for (const word of ['+00.0000+000.0000/', 'Filmed here', 'track words', 'loci', 'udta', 'meta']) assert.ok(!after.includes(word), word);
    // The same boxes in the same places; only those two kinds changed, to empty `free` ones.
    const [was, is] = [boxes(before), boxes(after)];
    assert.equal(was.length, is.length);
    let blanked = 0;
    was.forEach(([path, at, size], i) => {
      assert.deepEqual(is[i].slice(1), [at, size]);
      if (/\/(udta|meta)$/.test(path)) {
        blanked += 1;
        assert.match(is[i][0], /\/free$/);
        assert.ok(after.subarray(at + 8, at + size).every((byte) => byte === 0));
      } else if (!/\/(moov|trak)$/.test(path)) assert.ok(before.subarray(at, at + size).equals(after.subarray(at, at + size)), path);
    });
    assert.equal(blanked, 2);
    // Once more changes nothing.
    assert.ok((await bytes(await withoutPlace(new Blob([after])))).equals(after));
  });
}

test('a file that is not an MP4 goes on as it is, for the check to refuse', async () => {
  const { withoutPlace } = videoLib();
  for (const content of ['', 'RIFF....WEBPVP8 ......', '\0\0\0\x10ftypisom\0\0\0\0']) {
    const file = new Blob([content]);
    assert.ok((await bytes(await withoutPlace(file))).equals(Buffer.from(content)));
  }
});

test('what is sent is the blanked file, to the path it is for', async () => {
  const calls = [];
  const sent = [];
  globalThis.XMLHttpRequest = class {
    upload = {};
    open(method, url) {
      this.to = [method, url];
    }
    setRequestHeader(...header) {
      this.header = header;
    }
    send(body) {
      sent.push({ to: this.to, header: this.header, body });
      this.upload.onprogress({ lengthComputable: true, loaded: 1, total: 2 });
      this.status = 200;
      this.onload();
    }
  };
  const seen = [];
  const { sendVideo } = videoLib(calls);
  const before = fixture('place-last');
  const file = new File([before], 'me.mp4', { type: 'video/mp4' });
  assert.deepEqual(await sendVideo('/market/creator/profile/intro', file, (n) => seen.push(n)), { done: true });
  delete globalThis.XMLHttpRequest;
  assert.deepEqual(calls, [
    ['/market/creator/profile/intro', { size: before.length, content_type: 'video/mp4' }],
    ['/market/creator/profile/intro/confirm', { upload_id: 'u1' }],
  ]);
  assert.deepEqual(sent[0].to, ['PUT', 'https://bucket.test/put']);
  assert.deepEqual(seen, [50]);
  assert.ok(!(await bytes(sent[0].body)).includes('+00.0000+000.0000/'));
});

test('an intro may be 60 MB, a listing video 30 MB', async () => {
  const { videoProblem, INTRO_VIDEO, LISTING_VIDEO } = videoLib();
  const sized = (size, type = 'video/mp4') => ({ size, type, slice: () => new Blob([]) });
  assert.equal(await videoProblem(sized(60_000_001), INTRO_VIDEO), 'size');
  assert.equal(await videoProblem(sized(30_000_001), LISTING_VIDEO), 'size');
  // Under the limit it goes on to the codec (an empty file has none).
  assert.equal(await videoProblem(sized(30_000_001), INTRO_VIDEO), 'type');
  assert.equal(await videoProblem(sized(9, 'video/quicktime'), INTRO_VIDEO), 'type');
});

// ------------------------------------------------------------------- photos ---

function photoLib({ png = 500, jpeg = 500 } = {}) {
  const drawn = [];
  globalThis.createImageBitmap = async (file) => {
    if (file.name.startsWith('broken')) throw new Error('not a picture');
    return { width: 3200, height: 1600, close: () => undefined };
  };
  globalThis.document = {
    createElement: () => {
      const canvas = { getContext: () => ({ drawImage: (...args) => drawn.push(args), fillRect: () => undefined }) };
      canvas.toBlob = (done, type) => {
        drawn.push([canvas.width, canvas.height, type]);
        done(new Blob([Buffer.alloc(type === 'image/png' ? png : jpeg)], { type }));
      };
      return canvas;
    },
  };
  return { drawn, ...load('lib/photo.ts', { './api': { ApiError } }) };
}
const photo = (name, type, size = 40) => new File([Buffer.alloc(size, 7)], name, { type });

test('every photo is drawn again, a small one too', async () => {
  const { shrinkPhoto, drawn } = photoLib();
  const made = await shrinkPhoto(photo('me.jpeg', 'image/jpeg'));
  assert.deepEqual([made.name, made.type, made.size], ['me.jpg', 'image/jpeg', 500]);
  assert.deepEqual(drawn.at(-1), [1600, 800, 'image/jpeg']);
  // A logo keeps its see-through parts, while that fits in 1 MB.
  const logo = await shrinkPhoto(photo('logo.png', 'image/png'));
  assert.deepEqual([logo.name, logo.type], ['logo.png', 'image/png']);
  const heavy = photoLib({ png: 1_000_001 });
  assert.equal((await heavy.shrinkPhoto(photo('logo.png', 'image/png'))).type, 'image/jpeg');
  assert.equal((await heavy.todayPhoto(photo('card.png', 'image/png'))).name, 'today.jpg');
});

test('a photo that cannot be drawn is refused, never sent as it was', async () => {
  const { photoForm, shrinkPhoto } = photoLib();
  for (const file of [photo('broken.jpg', 'image/jpeg'), photo('a.gif', 'image/gif'), photo('a.heic', '')]) {
    assert.equal(await shrinkPhoto(file), null);
    await assert.rejects(photoForm(file, 'Take another photo'), (error) => error instanceof ApiError && error.message === 'Take another photo');
  }
  const form = await photoForm(photo('me.jpg', 'image/jpeg'), 'x');
  assert.equal(form.get('image').size, 500);
  for (const page of ['app/(app)/(seller)/creators/shop-profile/page.tsx', 'app/(app)/(studio)/studio/profile/page.tsx', 'components/market-v2/StudioHome.tsx']) {
    assert.match(src(page), /await photoForm\(file, t\('mkt\.photoBad'\)\)/, page);
  }
  delete globalThis.document;
  delete globalThis.createImageBitmap;
});

// ------------------------------------------------------------------ screens ---

const words = { en: marketV2En, bn: marketV2Bn };
const session = (locale) => ({
  useSession: () => ({
    locale,
    t: (key, vars = {}) => {
      assert.ok(words[locale][key], `${locale}: ${key}`);
      return Object.entries(vars).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), words[locale][key]);
    },
  }),
});
const player = load('components/market/DealVideo.tsx');
const ui = { Card: ({ children }) => createElement('section', null, children), ErrorState: () => null };
const parts = (locale) => ({
  '@/components/glass/toast': { toast: () => undefined },
  '@/components/market/DealVideo': player,
  '@/components/ui': ui,
  '@/lib/api': { api: {} },
  '@/lib/session': session(locale),
  '@/lib/video': videoLib(),
  './TodayViewer': { REASONS: ['ABUSE', 'PRIVATE_INFO', 'FAKE'] },
});
const card = (profile, locale = 'en') =>
  renderToStaticMarkup(createElement(load('components/market-v2/IntroCard.tsx', parts(locale)).IntroCard, { profile: { avatar_url: null, ...profile }, onChange: () => undefined }));

test('the creator reads what became of the video', () => {
  const url = 'https://files.test/a.mp4';
  for (const [locale, table] of Object.entries(words)) {
    const none = card({ intro_enabled: true, intro: null }, locale);
    assert.match(none, /data-state="NONE"/);
    for (const key of ['tip1', 'tip2', 'tip3', 'tip4', 'warn', 'pick']) assert.ok(none.includes(table[`mv.intro.${key}`]), key);
    assert.ok(!none.includes('data-testid="intro-remove"') && !none.includes('<video'));
    for (const state of ['LIVE', 'HELD']) {
      const html = card({ intro_enabled: true, intro: { url, seconds: 20, state } }, locale);
      assert.ok(html.includes(table[`mv.intro.${state}`]) && html.includes(table['mv.intro.replace']));
      assert.match(html, /<video[^>]*preload="none"/);
      assert.match(html, /data-testid="intro-remove"/);
    }
    const removed = card({ intro_enabled: true, intro: { url: null, seconds: null, state: 'REMOVED' } }, locale);
    assert.ok(removed.includes(table['mv.intro.REMOVED']) && removed.includes(table['mv.intro.pick']) && !removed.includes('<video'));
  }
});

test('switched off: nothing to add, and an old video can still be removed', () => {
  assert.equal(card({ intro_enabled: false, intro: null }), '');
  assert.equal(card({}), ''); // an older API
  assert.equal(card({ intro_enabled: false, intro: { url: null, seconds: null, state: 'REMOVED' } }), '');
  const html = card({ intro_enabled: false, intro: { url: 'https://files.test/a.mp4', seconds: 9, state: 'LIVE' } });
  assert.ok(html.includes(marketV2En['mv.intro.off']) && html.includes('data-testid="intro-remove"'));
  assert.ok(!html.includes('type="file"') && !html.includes(marketV2En['mv.intro.LIVE']));
});

test('a shop sees the block with its length and Report, only when there is a video', () => {
  const page = { handle: 'rima', display_name: 'Rima', avatar_urls: ['https://files.test/me.jpg'] };
  for (const locale of ['en', 'bn']) {
    const { MeetCreator } = load('components/market-v2/MeetCreator.tsx', parts(locale));
    const html = renderToStaticMarkup(createElement(MeetCreator, { page, intro: { url: 'https://files.test/a.mp4', seconds: 42 }, onReported: () => undefined }));
    assert.ok(html.includes(locale === 'en' ? 'Meet Rima' : 'Rima-এর পরিচয়') && html.includes('42'));
    assert.match(html, /<video[^>]*poster="https:\/\/files\.test\/me\.jpg"[^>]*preload="none"/);
    assert.match(html, /data-testid="intro-report"/);
  }
  const profile = src('app/(app)/(seller)/creators/profile/page.tsx');
  assert.match(profile, /\['meet', 'mv\.intro\.nav', intro !== null\]/);
  assert.match(profile, /\{intro \? <MeetCreator/);
});

test('the public page shows it under the top, without Report', () => {
  const { Meet } = load('app/(network)/meet.tsx', {
    '@/components/market/DealVideo': player,
    '@/lib/network': { copy, fill },
    './network.module.css': { default: {} },
  });
  const store = { display_name: 'Rima', avatar_urls: [], intro: { url: 'https://files.test/a.mp4', seconds: 9 } };
  const html = renderToStaticMarkup(createElement(Meet, { store, locale: 'en' }));
  assert.ok(html.includes('Meet Rima') && !/report/i.test(html) && !html.includes('autoplay'));
  for (const intro of [null, undefined]) assert.equal(renderToStaticMarkup(createElement(Meet, { store: { ...store, intro }, locale: 'bn' })), '');
  for (const page of ['app/(network)/views.tsx', 'app/(network)/shells.tsx']) assert.match(src(page), /<Meet store=\{store\} locale=\{locale\} \/>/, page);
});
