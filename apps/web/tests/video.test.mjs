import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const source = readFileSync(new URL('../lib/video.ts', import.meta.url), 'utf8');
// `./api` is for the browser; the header check needs none of it.
const { mp4Codec } = await import(
  `data:text/javascript,${encodeURIComponent(
    (await import('node:module')).stripTypeScriptTypes(source.replace("import { api } from './api';", 'const api = {};')),
  )}`
);

const box = (kind, ...content) => {
  const body = Buffer.concat(content.map((c) => Buffer.from(c)));
  const head = Buffer.alloc(8);
  head.writeUInt32BE(body.length + 8);
  head.write(kind, 4, 'latin1');
  return Buffer.concat([head, body]);
};
const file = (codec, last = true) => {
  const index = box('moov', box('mvhd', Buffer.alloc(20)), box('trak', Buffer.from(`....${codec}....`)));
  const pictures = box('mdat', Buffer.alloc(3000));
  return new Blob([box('ftyp', 'isom'), ...(last ? [pictures, index] : [index, pictures])]);
};

test('the codec is read from the index, wherever it is in the file', async () => {
  assert.equal(await mp4Codec(file('avc1')), 'avc1');
  assert.equal(await mp4Codec(file('avc1', false)), 'avc1');
  assert.equal(await mp4Codec(file('hvc1')), 'hvc1');
});

test('a file that is not an MP4 has no codec', async () => {
  assert.equal(await mp4Codec(new Blob([Buffer.from('RIFF....WEBPVP8 ................')])), null);
  assert.equal(await mp4Codec(new Blob([])), null);
  assert.equal(await mp4Codec(new Blob([box('ftyp', 'isom'), Buffer.from([0, 0, 0, 0])])), null);
});

test('every place that shows a video loads it only on play', () => {
  const player = readFileSync(new URL('../components/market/DealVideo.tsx', import.meta.url), 'utf8');
  assert.match(player, /preload="none"/);
  assert.match(player, /playsInline/);
  for (const page of [
    '../app/(network)/views.tsx',
    '../app/(network)/shells.tsx',
    '../app/(app)/(studio)/studio/deals/[slug]/page.tsx',
    '../app/admin/moderation/page.tsx',
  ]) {
    assert.match(readFileSync(new URL(page, import.meta.url), 'utf8'), /<DealVideo/, page);
  }
});
