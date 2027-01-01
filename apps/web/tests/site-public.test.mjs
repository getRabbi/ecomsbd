import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { courierName } from '../lib/couriers.ts';
import {
  comingSoonProtections,
  creatorSignupHref,
  directoryQuery,
  CTA_POSITIONS,
  ctaPosition,
  FEATURE_KEYS,
  KNOWN_COURIERS,
  marketLive,
  NOT_BUILT,
  parseSiteConfig,
  requestAccessHref,
  signupHref,
  SITE_CONFIG_OFF,
  siteCouriers,
  SITE_PAGE_CODES,
  SITE_PUBLIC_ROUTES,
  verifiedViews,
  workModes,
} from '../lib/site-config.ts';
import { feeWords } from '../lib/fee-words.ts';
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
    assert.equal(config.pricing, null);
    assert.deepEqual(config.offers, []);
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
    assert.match(t.faq.couriers.a, /\{couriers\}/);
    // The business preview's sample shop is labelled "Preview · sample shop"; it is the only other place.
    const named = strings({ ...t, business: { ...t.business, screen: {} } }).filter((line) => /Steadfast|Pathao|RedX|Carrybee/.test(line));
    assert.deepEqual(named, [], locale);
  }
});

test('the first glance speaks to both audiences, each through its own door (WP-S2)', () => {
  const en = siteCopy.en.hero;
  assert.equal(en.title, 'Sellers bring products. Creators bring buyers.');
  assert.equal(siteCopy.bn.hero.title, 'সেলার আনে পণ্য। ক্রিয়েটর আনে ক্রেতা।');
  // Seller door: commission on delivered orders, or a fixed price for a video.
  assert.match(en.seller.line2, /delivered orders/);
  assert.match(en.seller.line2, /fixed price for a video/);
  // Creator door: both ways to earn.
  for (const word of ['delivered order', 'video segments', 'overlays', 'Reels']) assert.ok(en.creator.line2.includes(word), word);
  assert.equal(en.seller.cta, 'Start free as a seller');
  assert.equal(en.creator.cta, 'Join free as a creator');
  // U8: anyone can join as a creator; there is no "Request early access" button.
  assert.equal(en.creator.ctaEarly, undefined);
  assert.equal(en.seller.jump, "I'm a seller");
  assert.equal(en.creator.jump, "I'm a creator");
  // The hero's 3D object uses generic names only.
  for (const locale of ['en', 'bn']) {
    assert.equal(siteCopy[locale].hero.object.handle, '@creator');
    assert.equal(siteCopy[locale].hero.object.code, 'CREATOR10');
  }
});

test('Deals and Explore appear only when the public market is live', () => {
  assert.equal(marketLive(SITE_CONFIG_OFF), false);
  assert.equal(marketLive(parseSiteConfig(ALL_ON)), true);
  assert.equal(marketLive(parseSiteConfig({ ...ALL_ON, market: { public: false, creator_signup: 'OPEN' } })), false);
});

test('verified views carry a status per platform, never live without verification', () => {
  assert.deepEqual(
    verifiedViews(SITE_CONFIG_OFF).map((row) => row.platform),
    ['youtube', 'facebook', 'instagram', 'tiktok'],
  );
  for (const row of verifiedViews(SITE_CONFIG_OFF)) assert.notEqual(row.state, 'LIVE', row.platform);
  const on = Object.fromEntries(verifiedViews(parseSiteConfig(ALL_ON)).map((row) => [row.platform, row.state]));
  assert.notEqual(on.facebook, 'LIVE');
  assert.notEqual(on.tiktok, 'LIVE');
});

test('every sign-up link goes to the workspace origin with the role preselected', () => {
  assert.equal(signupHref('seller', 'bn', '/home'), 'https://app.ecomsbd.com/signup?as=seller&next=%2Fhome&lang=bn');
  assert.equal(signupHref('creator', 'en', '/studio'), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio&lang=en');
  assert.equal(signupHref(null, 'bn'), 'https://app.ecomsbd.com/signup?lang=bn');
  assert.equal(requestAccessHref('campaign', 'bn'), 'https://app.ecomsbd.com/signup?as=seller&next=%2Fhome%3Faccess%3Dcampaign&lang=bn');
});

test('no claims the business cannot back', () => {
  const text = strings(siteCopy).join('\n');
  assert.doesNotMatch(text, /official partner|partnered with|trusted by|ISO ?27001|SOC ?2|PCI|testimonial|\d+\+ (sellers|shops|creators)/i);
});

test('a price is shown only when the whole Pricing Book answer is there', () => {
  const pricing = {
    version: 3,
    seller_fee_bps: 1000,
    creator_fee_bps: 0,
    vat_bps: 1500,
    vat_included: true,
    benefits: { metered: false, sms_segments: 100, auto_calls: 10 },
    ad_bonus: { sms_per_1000: 50, calls_per_1000: 5, sms_cap: 1000, calls_cap: 100 },
  };
  assert.equal(parseSiteConfig({ pricing }).pricing.seller_fee_bps, 1000);
  // An API from before the withdrawal fee still has a whole price, without that fee.
  for (const [given, read] of [[undefined, 0], [0, 0], [250, 250], ['250', 0], [-1, 0]]) {
    assert.equal(parseSiteConfig({ pricing: { ...pricing, payout_fee_bps: given } }).pricing.payout_fee_bps, read);
  }
  for (const broken of [null, {}, { ...pricing, seller_fee_bps: '1000' }, { ...pricing, seller_fee_bps: 20_000 }, { ...pricing, ad_bonus: {} }]) {
    assert.equal(parseSiteConfig({ pricing: broken }).pricing, null);
  }
  const offer = { id: 'a', name_en: 'n', name_bn: 'n', rule_en: 'r', rule_bn: 'r', ends_at: '2027-01-01T00:00:00Z' };
  assert.deepEqual(parseSiteConfig({ offers: [offer, { id: 'b' }, null] }).offers, [offer]);
});

test('the fees page takes every number from the site config', async () => {
  const page = await readFile(new URL('../components/site/FeesPage.tsx', import.meta.url), 'utf8');
  const table = await readFile(new URL('../components/site/FeeTable.tsx', import.meta.url), 'utf8');
  const numbers = await readFile(new URL('../components/site/FeeNumbers.tsx', import.meta.url), 'utf8');
  assert.match(table, /if \(!config\.pricing\) return null;/);
  assert.match(page, /<FeePlans t=\{t\}/);
  assert.match(numbers, /const \{ locale, book \} = usePrices\(\);/);
  // No fee, price or free amount is typed into the words.
  const words = strings([siteCopy.en.fees, feeWords.en, siteCopy.bn.fees, feeWords.bn, siteCopy.en.faq.fee, siteCopy.bn.faq.fee, siteCopy.en.payout, siteCopy.bn.payout]).join('\n');
  assert.doesNotMatch(words, /[0-9০-৯]+\s?%|৳\s?[0-9০-৯]/);
});

test('the fee table carries one early-access note, not a badge per row', async () => {
  const fees = await readFile(new URL('../components/site/FeeTable.tsx', import.meta.url), 'utf8');
  assert.equal((fees.match(/<StatusBadge /g) ?? []).length, 1);
  assert.match(fees, /earlyNote \? \(/);
});

// ------------------------------------------------------------ WP-S3 ---

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test("a creator's invite survives sign-up and lands in the Studio", () => {
  assert.equal(creatorSignupHref('bn'), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio&lang=bn');
  assert.equal(
    creatorSignupHref('en', 'rima_styles'),
    'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio%3Fref%3Drima_styles&lang=en',
  );
  // A ref that is not a handle is dropped, not passed on.
  assert.equal(creatorSignupHref('en', '<script>'), 'https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio&lang=en');
});

test('/earn: both languages render the creator page; ?ref is read in the browser', async () => {
  // Step 2.5: the static page is the only one (the app 301s /earn to ecomsbd.com, query kept).
  for (const path of ['../app/(network)/earn/page.site.tsx', '../app/(network)/bn/earn/page.site.tsx']) {
    const source = await read(path);
    assert.match(source, /<EarnPage locale="(en|bn)" refCode=\{null\} \/>/);
    assert.match(source, /siteMetadata\('\/earn'/);
  }
  assert.match(await read('../components/site/RolePages.tsx'), /EarnRef/);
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
      const page = await read(`../app/(site)/${prefix}${route}/page.site.tsx`);
      assert.ok(page.includes(`siteMetadata('/${route}'`), `${prefix}${route}`);
    }
  }
});

const CTA_FILES = [
  'SiteHome.tsx',
  'SiteChrome.tsx',
  'RolePages.tsx',
  'ExplorePage.tsx',
  'Door.tsx',
  'Header.tsx',
  'MobileMenu.tsx',
  'SplitToggle.tsx',
  'FinalDoors.tsx',
];

test('role buttons are marked for the funnel beacon', async () => {
  const sources = await Promise.all(CTA_FILES.map((f) => read(`../components/site/${f}`)));
  const all = sources.join(' ');
  for (const role of ['seller', 'creator']) assert.match(all, new RegExp(`data-cta="${role}"`));
  assert.equal((sources[0].match(/data-cta=\{reader\} data-cta-pos="(hero|final|mobile_row)"/g) ?? []).length, 3);
  // The doors mark their button with the role they open.
  assert.match(sources[CTA_FILES.indexOf('Door.tsx')], /data-cta=\{role\}/);
  // Every sign-up link on these pages carries a role marker.
  for (const source of sources) {
    for (const tag of source.match(/<a [^>]*href=\{(sellerSignup\(locale\)|creatorSignup\(locale\)|creatorSignupHref\([^)]*\))\}[^>]*>/gs) ?? []) {
      assert.match(tag, /data-cta=("(seller|creator)"|\{role\})/, tag);
    }
  }
});

test('a role button says where it sits, from the list the API stores (WP-S2)', async () => {
  const api = await read('../../../backend/app/api/v1/site_public.py');
  const stored = [...api.match(/POSITIONS = frozenset\(\{([^}]*)\}\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  assert.deepEqual([...CTA_POSITIONS].sort(), stored.sort());
  assert.equal(ctaPosition('hero'), 'hero');
  assert.equal(ctaPosition('mobile_row'), 'mobile_row');
  assert.equal(ctaPosition('sidebar'), null);
  assert.equal(ctaPosition(null), null);
  const sources = (await Promise.all(CTA_FILES.map((f) => read(`../components/site/${f}`)))).join(' ');
  const used = new Set([...sources.matchAll(/data-cta-pos="([a-z_]+)"/g)].map((m) => m[1]));
  for (const position of used) assert.ok(CTA_POSITIONS.includes(position), position);
  // The homepage marks its buttons with the reader they are for.
  for (const position of ['split', 'final', 'header']) assert.ok(used.has(position), position);
  // The doors pass theirs through (hero or final).
  assert.match(sources, /data-cta-pos=\{position\}/);
  assert.match(sources, /position="hero"/);
  assert.match(sources, /position="final"/);
  // The beacon reads it from the clicked button.
  const beacon = await read('../components/site/beacon.tsx');
  assert.match(beacon, /ctaPosition\(/);
  assert.match(beacon, /data-cta-pos/);
});

test('the share card is the new hero, in the page language (WP-S2)', async () => {
  const { stat } = await import('node:fs/promises');
  const metadata = await read('../components/site/metadata.ts');
  assert.match(metadata, /ogImage\(locale\)[\s\S]*images: \[\{ url: image, width: 1200, height: 630/);
  assert.doesNotMatch(metadata, /og-image\.jpg/);
  for (const locale of ['en', 'bn']) {
    const file = new URL(`../public/brand/og-${locale}.v2.jpg`, import.meta.url);
    const bytes = await readFile(file);
    assert.equal(bytes[0], 0xff, `${locale}: a JPEG`);
    assert.equal(bytes[1], 0xd8, `${locale}: a JPEG`);
    assert.ok((await stat(file)).size < 300 * 1024, `${locale}: small enough to share`);
  }
});
