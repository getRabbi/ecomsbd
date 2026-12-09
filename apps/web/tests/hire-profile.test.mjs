import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  availabilityLine, channelTab, channelWords, embedUrl, FORMAT_CODES, formatName, profileJsonLd, termsLine,
} from '../lib/channel.ts';
import { buildTerms, hireBn, hireEn, packageModels, paisaToTaka, splitList, takaToPaisa } from '../lib/hire.ts';

/** V6 WP-H1.3: the channel profile and the rate-card editor's rules. */

test('every V6 string has English and Bangla', () => {
  assert.deepEqual(Object.keys(hireBn).sort(), Object.keys(hireEn).sort());
  assert.deepEqual(Object.keys(channelWords.bn).sort(), Object.keys(channelWords.en).sort());
  for (const [key, value] of Object.entries(hireBn)) assert.match(value, /[ঀ-৿]/, key);
});

test('the format names cover the backend catalogue', () => {
  const yaml = readFileSync(new URL('../../../backend/app/hires/formats.yaml', import.meta.url), 'utf8');
  const codes = [...yaml.matchAll(/- code: (\w+)/g)].map((m) => m[1]);
  assert.deepEqual([...FORMAT_CODES].sort(), codes.sort());
  assert.match(formatName('SHORT_VIDEO', 'bn'), /রিল/);
});

test('each pricing model reads as one line', () => {
  assert.equal(termsLine({ model: 'FLAT', price_paisa: 300000 }, 'en'), '৳3,000');
  assert.equal(
    termsLine({ model: 'CPM', rate_per_1000_paisa: 15000, cap_paisa: 800000 }, 'en'),
    '৳150 per 1,000 verified views, up to ৳8,000',
  );
  const hybrid = termsLine({ model: 'HYBRID', base: { model: 'FLAT', price_paisa: 5000 }, cpa: {} }, 'en');
  assert.match(hybrid, /^৳50 \+ commission/);
});

test('taka text becomes exact paisa, junk becomes null', () => {
  assert.equal(takaToPaisa('1,500.5'), 150050);
  assert.equal(takaToPaisa('১৫০'), 15000);
  for (const bad of ['', '-5', '1.234', 'abc', '1e5']) assert.equal(takaToPaisa(bad), null, bad);
  assert.equal(paisaToTaka(150050), '1500.50');
  assert.equal(paisaToTaka(undefined), '');
});

test('terms are built only from complete amounts', () => {
  assert.deepEqual(
    buildTerms('CPM', { rate_per_1000_paisa: '150', cap_paisa: '8000' }, null),
    { model: 'CPM', rate_per_1000_paisa: 15000, cap_paisa: 800000 },
  );
  assert.equal(buildTerms('CPM', { rate_per_1000_paisa: '150' }, null), null);
  assert.equal(buildTerms('FLAT', { price_paisa: '0' }, null), null);
  const low = { base_paisa: '100', rate_per_1000_paisa: '1', cap_paisa: '99' };
  assert.equal(buildTerms('FLAT_PLUS_CPM', low, null), null);
  assert.equal(buildTerms('FLAT', { price_paisa: '10' }, 'PERPETUAL').licence, 'PERPETUAL');
});

test('CPM is offered only where the format allows it on that platform', () => {
  const overlay = {
    code: 'OVERLAY_CORNER', platforms: ['youtube', 'facebook_profile'], pricing: ['FLAT', 'CPM', 'HYBRID'],
    cpm_platforms: ['youtube'], sla_days: 10, licensed: false,
  };
  assert.deepEqual(packageModels(overlay, 'youtube'), ['FLAT', 'CPM']);
  assert.deepEqual(packageModels(overlay, 'facebook_profile'), ['FLAT']);
});

test('embeds use known ids and hosts only', () => {
  assert.equal(
    embedUrl({ platform: 'youtube', content_id: 'dQw4w9WgXcQ', url: 'x' }),
    'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ',
  );
  assert.equal(embedUrl({ platform: 'youtube', content_id: '"><script>', url: 'x' }), null);
  assert.equal(embedUrl({ platform: 'facebook_page', content_id: '1', url: 'javascript:alert(1)' }), null);
  assert.equal(embedUrl({ platform: 'instagram', content_id: '1', url: 'https://www.instagram.com/p/x' }), null);
});

test('availability, tabs and lists', () => {
  const now = new Date('2026-12-07T00:00:00Z');
  assert.equal(availabilityLine({ status: 'BUSY', until: '2026-12-01T00:00:00Z' }, 'en', now), 'Open for work');
  assert.match(availabilityLine({ status: 'BUSY', until: '2027-01-10T00:00:00Z' }, 'en', now), /^Busy until/);
  assert.equal(channelTab('rates'), 'rates');
  assert.equal(channelTab('../x'), 'home');
  assert.deepEqual(splitList('a, b,\n a ,'), ['a', 'b']);
});

test('structured data states only verified follower counts', () => {
  const stat = { title: null, handle: null, median_views: null, engagement_bps: null, read_at: null };
  const ld = profileJsonLd(
    { display_name: 'Rima', handle: 'rima', bio_en: null },
    {
      stats: [
        { ...stat, platform: 'youtube', url: 'https://y', followers: 12000, source: 'L1' },
        { ...stat, platform: 'facebook_page', url: 'https://f', followers: 99999, source: 'L0' },
      ],
    },
    'https://ecomsbd.com',
  );
  assert.deepEqual(ld.mainEntity.interactionStatistic.map((s) => s.userInteractionCount), [12000]);
});
