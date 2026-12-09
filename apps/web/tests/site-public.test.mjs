import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { courierName } from '../lib/couriers.ts';
import {
  comingSoonProtections,
  creatorSignupHref,
  directoryQuery,
  FEATURE_KEYS,
  KNOWN_COURIERS,
  NOT_BUILT,
  parseSiteConfig,
  requestAccessHref,
  signupHref,
  SITE_CONFIG_OFF,
  siteCouriers,
  SITE_PAGE_CODES,
  SITE_PUBLIC_ROUTES,
  workModes,
} from '../lib/site-config.ts';
import { listOr, siteCopy } from '../lib/site-copy.ts';

/**
 * WP-S1b: the public site's contract with the API (`GET /v1/public/site-config`)
 * and the words it is allowed to say.
 */

function shape(value) {
  if (Array.isArray(value)) return value.map(shape);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, shape(value[key])]));
  }
  return typeof value;
}

function strings(value) {
  if (typeof value === 'string') return [value];
  if (Array.isArray(value)) return value.flatMap(strings);
  if (value && typeof value === 'object') return Object.values(value).flatMap(strings);
  return [];
}

const ALL_ON = {
  market: { public: true, creator_signup: 'OPEN' },
  hire: { enabled: true, campaigns: true, direct: true, swarm: true, cpm: true, explore: true },
  money: { escrow_live: false },
  disputes: true,
  verified_platforms: ['youtube'],
  couriers: ['steadfast', 'pathao', 'redx'],
};

test('Bangla and English say the same things', () => {
  assert.deepEqual(shape(siteCopy.bn), shape(siteCopy.en));
});

test('without an answer nothing is live: built features are early access, the rest coming soon', () => {
  for (const config of [SITE_CONFIG_OFF, parseSiteConfig(null), parseSiteConfig({})]) {
    for (const key of FEATURE_KEYS) {
      assert.equal(config.status[key], NOT_BUILT.has(key) ? 'COMING_SOON' : 'EARLY_ACCESS', key);
    }
    assert.equal(config.fees, null);
    assert.equal(config.market.creator_signup, 'CLOSED');
  }
});

test('coming soon is only for what is not built or blocked', () => {
  assert.deepEqual([...NOT_BUILT].sort(), ['escrow', 'views_facebook', 'views_instagram', 'views_tiktok']);
  // Commission deals, campaigns, direct hire, swarm and every pricing model are built.
  const off = parseSiteConfig({});
  for (const key of ['commission', 'campaign', 'direct', 'swarm', 'flat', 'cpm', 'cpc', 'delivered', 'views_youtube']) {
    assert.equal(off.status[key], 'EARLY_ACCESS', key);
  }
});

test('a feature is live only when its switches say so, whatever the status map claims', () => {
  const claimed = Object.fromEntries(FEATURE_KEYS.map((key) => [key, 'LIVE']));
  const config = parseSiteConfig({ status: claimed });
  for (const key of FEATURE_KEYS) assert.notEqual(config.status[key], 'LIVE', key);

  const on = parseSiteConfig(ALL_ON);
  assert.deepEqual(workModes(on), { commission: 'LIVE', campaign: 'LIVE', direct: 'LIVE', swarm: 'LIVE' });
  assert.equal(on.status.views_youtube, 'LIVE');
  assert.equal(on.status.cpm, 'LIVE');
  // Escrow off and Meta/TikTok not verified: still coming soon.
  assert.equal(on.status.escrow, 'COMING_SOON');
  assert.deepEqual(comingSoonProtections(on), { escrow: true, views: ['facebook', 'instagram', 'tiktok'] });
});

test('per 1,000 views is never live without a verified platform', () => {
  const config = parseSiteConfig({ ...ALL_ON, verified_platforms: [] });
  assert.equal(config.status.cpm, 'EARLY_ACCESS');
});

test('the API can hold a live switch back to early access', () => {
  const config = parseSiteConfig({ ...ALL_ON, status: { swarm: 'EARLY_ACCESS' } });
  assert.equal(config.status.swarm, 'EARLY_ACCESS');
  assert.equal(config.status.campaign, 'LIVE');
});

test('couriers named on the site have an adapter, and come from the API when it answers', () => {
  for (const code of KNOWN_COURIERS) assert.notEqual(courierName(code), code, `${code} has a display name`);
  assert.deepEqual(parseSiteConfig({ couriers: ['redx', 'ecourier', 'steadfast'] }).couriers, ['steadfast', 'redx']);
  assert.deepEqual(siteCouriers(parseSiteConfig({ couriers: ['pathao'] })), ['pathao']);
  // No answer: no courier is named (the copy says "your courier").
  assert.deepEqual(siteCouriers(SITE_CONFIG_OFF), []);
  assert.equal(listOr(['Steadfast', 'Pathao', 'RedX'], 'en'), 'Steadfast, Pathao or RedX');
  assert.equal(listOr(['Steadfast', 'Pathao'], 'bn'), 'Steadfast বা Pathao');
});

test('no courier is named in copy except through the config', () => {
  for (const locale of ['en', 'bn']) {
    const t = siteCopy[locale];
    assert.match(t.how.seller[0].body, /\{couriers\}/);
    // The business preview's sample shop is labelled "Preview · sample shop"; it is the only other place.
    const named = strings({ ...t, business: { ...t.business, screen: {} } }).filter((line) => /Steadfast|Pathao|RedX|Carrybee/.test(line));
    assert.deepEqual(named, [], locale);
  }
});

test('the first glance covers both ways to work with a creator', () => {
  const lead = siteCopy.en.hero.lead;
  for (const word of ['commission', 'delivered orders', 'video segment', 'overlay', 'Reel', 'live']) {
    assert.ok(lead.includes(word), word);
  }
  assert.match(siteCopy.en.hero.what, /^ecomsbd /);
  assert.match(siteCopy.bn.hero.what, /^ecomsbd /);
  assert.equal(siteCopy.en.hero.seller.cta, 'Start as a seller');
  assert.equal(siteCopy.en.hero.creator.cta, 'Join as a creator');
  assert.equal(siteCopy.en.hero.creator.ctaEarly, 'Request early access');
});

test('every sign-up link goes to the workspace origin with the role preselected', () => {
  assert.equal(signupHref('seller', '/home'), 'https://app.ecomsbd.com/signup?as=seller&next=%2Fhome');
  assert.equal(signupHref('creator', '/studio'), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio');
  assert.equal(requestAccessHref('campaign'), 'https://app.ecomsbd.com/signup?as=seller&next=%2Fhome%3Faccess%3Dcampaign');
});

test('no claims the business cannot back', () => {
  const text = strings(siteCopy).join('\n');
  assert.doesNotMatch(text, /official partner|partnered with|trusted by|ISO ?27001|SOC ?2|PCI|testimonial|\d+\+ (sellers|shops|creators)/i);
});

test('free launch is read from the API and is off without an answer', () => {
  assert.deepEqual(SITE_CONFIG_OFF.billing, { free_launch: false, purchases: false });
  assert.deepEqual(parseSiteConfig({ billing: { free_launch: true, purchases: false } }).billing, {
    free_launch: true,
    purchases: false,
  });
});

test('the fee table carries one early-access note, not a badge per row', async () => {
  const parts = await readFile(new URL('../components/site/parts.tsx', import.meta.url), 'utf8');
  const fees = parts.slice(parts.indexOf('export function Fees('), parts.indexOf('// ------------------------------------------------------------------ faq ---'));
  assert.equal((fees.match(/<Status /g) ?? []).length, 1);
  assert.match(fees, /earlyNote \?/);
});

// ------------------------------------------------------------ WP-S3 ---

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test("a creator's invite survives sign-up and lands in the Studio", () => {
  assert.equal(creatorSignupHref(), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio');
  assert.equal(
    creatorSignupHref('rima_styles'),
    'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio%3Fref%3Drima_styles',
  );
  // A ref that is not a handle is dropped, not passed on.
  assert.equal(creatorSignupHref('<script>'), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio');
});

test('/earn reads ?ref and both languages render the new creator page', async () => {
  for (const path of ['../app/(network)/earn/page.tsx', '../app/(network)/bn/earn/page.tsx']) {
    const source = await read(path);
    assert.match(source, /<EarnPage locale="(en|bn)" refCode=\{typeof ref === 'string' \? ref : null\} \/>/);
    assert.match(source, /siteMetadata\('\/earn'/);
  }
});

test('the directory query keeps only what the API accepts', () => {
  assert.deepEqual(directoryQuery({}), { sort: 'level', niche: null, platform: null, offset: 0 });
  assert.deepEqual(directoryQuery({ sort: 'rising', niche: 'mens-fashion', platform: 'tiktok', offset: '24' }), {
    sort: 'rising',
    niche: 'mens-fashion',
    platform: 'tiktok',
    offset: 24,
  });
  assert.deepEqual(directoryQuery({ sort: 'price', niche: 'DROP TABLE', platform: 'x', offset: '-5' }), {
    sort: 'level',
    niche: null,
    platform: null,
    offset: 0,
  });
  assert.equal(directoryQuery({ offset: '99999' }).offset, 960);
  assert.equal(directoryQuery({ sort: ['rising', 'level'] }).sort, 'rising');
});

test('every page code the site sends is one the API stores', async () => {
  const api = await read('../../../backend/app/api/v1/site_public.py');
  const pages = new Set([...api.match(/PAGES = frozenset\(\{([^}]*)\}\)/)[1].matchAll(/"([a-z]+)"/g)].map((m) => m[1]));
  for (const code of Object.values(SITE_PAGE_CODES)) assert.ok(pages.has(code), code);
  // The beacon is mounted on every public page through the shared shell.
  assert.match(await read('../components/site/SiteChrome.tsx'), /<SiteBeacon page=\{sitePageCode\(path\)\}/);
});

test('every inner page is in the sitemap with hreflang and has its own metadata', async () => {
  const sitemap = await read('../app/sitemap.ts');
  for (const route of SITE_PUBLIC_ROUTES) {
    assert.match(sitemap, new RegExp(`'/${route}'`), route);
    for (const prefix of ['', 'bn/']) {
      const page = await read(`../app/(site)/${prefix}${route}/page.tsx`);
      assert.ok(page.includes(`siteMetadata('/${route}'`), `${prefix}${route}`);
    }
  }
});

test('role buttons are marked for the funnel beacon', async () => {
  const sources = await Promise.all(
    ['SiteHome.tsx', 'SiteChrome.tsx', 'RolePages.tsx', 'ExplorePage.tsx'].map((f) => read(`../components/site/${f}`)),
  );
  const all = sources.join(' ');
  for (const role of ['seller', 'creator']) assert.match(all, new RegExp(`data-cta="${role}"`));
  // Every sign-up link on these pages carries a role marker.
  for (const source of sources) {
    for (const tag of source.match(/<a [^>]*href=\{(SELLER_SIGNUP|CREATOR_SIGNUP|creatorSignupHref\([^)]*\))\}[^>]*>/g) ?? []) {
      assert.match(tag, /data-cta="(seller|creator)"/, tag);
    }
  }
});
