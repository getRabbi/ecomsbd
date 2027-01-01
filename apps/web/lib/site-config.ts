import { studioHref } from './market-growth.ts';
import { parseTimeline, type Timeline } from './money-timeline.ts';
import type { Plan, PlanNext } from './plans.ts';

/**
 * WP-S1: what the public site may say is live, from `GET /v1/public/site-config`.
 *
 * Every section of ecomsbd.com renders from this answer. A feature that is off
 * is shown as "Coming soon" or not at all, so the site can never promise more
 * than the API serves. The API answers from its flags, settings and the Pricing
 * Book and caches the answer for 60 s; the pages are edge-cached for the
 * same time (`next.config.ts`), so this is called once a minute at most.
 */

export type SignupState = 'OPEN' | 'ALLOWLIST' | 'CLOSED';
export type VerifiedPlatform = 'youtube' | 'facebook' | 'instagram' | 'tiktok';
/** The numbers of one version of the Pricing Book that the site prints. */
export interface SitePrices {
  seller_fee_bps: number;
  creator_fee_bps: number;
  /** Kept from what a creator withdraws from the ecomsbd balance; 0 from an older API. */
  payout_fee_bps: number;
  benefits: { metered: boolean; sms_segments: number; auto_calls: number };
  ad_bonus: { sms_per_1000: number; calls_per_1000: number; sms_cap: number; calls_cap: number };
  /** Plans (PLANS_PROMPT.md): Free and the plans on sale, cheapest first; [] from an older API. */
  plans: Plan[];
  /** SMS and call packs on sale: code, kind, units, price. */
  packs: { code: string; kind: 'SMS' | 'CALLS'; name_en: string; name_bn: string; units: number; price_paisa: number }[];
}

/** The Pricing Book's public part (`pricing`): the only numbers the site may show. */
export interface SitePricing extends SitePrices {
  vat_bps: number;
  /** Since when these prices count; null from an older API. */
  since: string | null;
  /**
   * The version that waits for its day: the "From {date}" line before it, and the prices of the
   * page from that moment on (`lib/site-price.ts`), even when the API does not answer.
   */
  next: (SitePrices & PlanNext) | null;
}

/** An offer that runs now and is advertised (`offers`). */
export interface SiteOffer {
  id: string;
  /** `WELCOME_DEAL` is the one the homepage names. */
  type?: string;
  /** One per person, after proving a mobile number. */
  needs_phone?: boolean;
  name_en: string;
  name_bn: string;
  rule_en: string;
  rule_bn: string;
  ends_at: string;
}

export interface SiteConfig {
  market: {
    /** The public network: /deals, storefronts, /go links. */
    public: boolean;
    creator_signup: SignupState;
    /** At least one deal is open to take now: only then does a link to the deals show (D5). */
    open_deals: boolean;
  };
  hire: {
    enabled: boolean;
    campaigns: boolean;
    direct: boolean;
    swarm: boolean;
    cpm: boolean;
    explore: boolean;
  };
  money: {
    /** ESCROW settlement through a live payment partner. Never claimed otherwise. */
    escrow_live: boolean;
    /** Every shop on the web can pay ecomsbd online (EPS). A pilot shop does not count. */
    online_payments: boolean;
  };
  /** When the money of a delivered order moves; null from an older API. */
  timeline: Timeline | null;
  disputes: boolean;
  /** Platforms whose views ecomsbd reads from the platform's own API. */
  verified_platforms: VerifiedPlatform[];
  pricing: SitePricing | null;
  offers: SiteOffer[];
  /** Real counts, already withheld by the API below k = 5. */
  counts: { live_deals: number | null; creators: number | null };
  /** Couriers a shop can book today (adapter built and its switch on); null = not known. */
  couriers: string[] | null;
  /** LIVE, EARLY_ACCESS or COMING_SOON for every feature the site names. */
  status: Record<FeatureKey, FeatureState>;
}

/**
 * Three states, never more (operator, 2026-12-10):
 * - LIVE: built and open;
 * - EARLY_ACCESS: built, opening in stages (a neutral badge and "Request access");
 * - COMING_SOON: not built, or blocked outside ecomsbd. Today that is only
 *   payment protection (escrow) and verified views on Facebook, Instagram and
 *   TikTok.
 */
export type FeatureState = 'LIVE' | 'EARLY_ACCESS' | 'COMING_SOON';

export const FEATURE_KEYS = [
  'commission',
  'campaign',
  'direct',
  'swarm',
  'flat',
  'cpm',
  'cpc',
  'delivered',
  'escrow',
  'views_youtube',
  'views_facebook',
  'views_instagram',
  'views_tiktok',
] as const;
export type FeatureKey = (typeof FEATURE_KEYS)[number];

/** Features whose code is not in the product yet, or waits on a partner. */
export const NOT_BUILT: ReadonlySet<FeatureKey> = new Set([
  'escrow',
  'views_facebook',
  'views_instagram',
  'views_tiktok',
]);

/** Couriers with an adapter in the API; any other name from the API is ignored. */
export const KNOWN_COURIERS = ['steadfast', 'pathao', 'redx', 'carrybee'] as const;

function isOn(c: Omit<SiteConfig, 'status'>, key: FeatureKey): boolean {
  switch (key) {
    case 'commission':
    case 'delivered':
      return c.market.public;
    case 'campaign':
      return c.hire.campaigns;
    case 'direct':
      return c.hire.direct;
    case 'swarm':
      return c.hire.swarm;
    case 'flat':
    case 'cpc':
      return c.hire.enabled;
    case 'cpm':
      // Per 1,000 views is only honest where the views are read from the platform.
      return c.hire.cpm && c.verified_platforms.length > 0;
    case 'escrow':
      return c.money.escrow_live;
    case 'views_youtube':
      return c.hire.enabled && c.verified_platforms.includes('youtube');
    case 'views_facebook':
      return c.hire.enabled && c.verified_platforms.includes('facebook');
    case 'views_instagram':
      return c.hire.enabled && c.verified_platforms.includes('instagram');
    case 'views_tiktok':
      return c.hire.enabled && c.verified_platforms.includes('tiktok');
  }
}

/**
 * The state of every feature. The API's word is taken for EARLY_ACCESS and
 * COMING_SOON, but LIVE only when the switches it sent agree: a feature is
 * never shown live on the strength of one field. Without an answer, a built
 * feature is EARLY_ACCESS and the rest COMING_SOON.
 */
export function featureStates(c: Omit<SiteConfig, 'status'>, raw?: unknown): Record<FeatureKey, FeatureState> {
  const given = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
  const out = {} as Record<FeatureKey, FeatureState>;
  for (const key of FEATURE_KEYS) {
    const fallback: FeatureState = NOT_BUILT.has(key) ? 'COMING_SOON' : 'EARLY_ACCESS';
    const on = isOn(c, key);
    const value = given[key];
    if (on) out[key] = value === 'EARLY_ACCESS' || value === 'COMING_SOON' ? value : 'LIVE';
    else out[key] = value === 'EARLY_ACCESS' || value === 'COMING_SOON' ? value : fallback;
  }
  return out;
}

const OFF_BASE: Omit<SiteConfig, 'status'> = {
  market: { public: false, creator_signup: 'CLOSED', open_deals: false },
  hire: { enabled: false, campaigns: false, direct: false, swarm: false, cpm: false, explore: false },
  money: { escrow_live: false, online_payments: false },
  timeline: null,
  disputes: false,
  verified_platforms: [],
  pricing: null,
  offers: [],
  counts: { live_deals: null, creators: null },
  couriers: null,
};

/** The answer when the API cannot be reached: nothing is claimed. */
export const SITE_CONFIG_OFF: SiteConfig = { ...OFF_BASE, status: featureStates(OFF_BASE) };

const PLATFORMS: readonly VerifiedPlatform[] = ['youtube', 'facebook', 'instagram', 'tiktok'];
const SIGNUP: readonly SignupState[] = ['OPEN', 'ALLOWLIST', 'CLOSED'];

function bool(value: unknown): boolean {
  return value === true;
}

function count(value: unknown): number | null {
  // k-anonymity is the API's job; this only refuses anything that is not a real count.
  return typeof value === 'number' && Number.isInteger(value) && value >= 5 ? value : null;
}

/**
 * Reads an answer defensively: an unknown or missing field is "off". The site
 * would rather under-claim for a minute than show a feature that is not live.
 */
export function parseSiteConfig(raw: unknown): SiteConfig {
  if (!raw || typeof raw !== 'object') return SITE_CONFIG_OFF;
  const body = raw as Record<string, Record<string, unknown> | unknown>;
  const market = (body.market ?? {}) as Record<string, unknown>;
  const hire = (body.hire ?? {}) as Record<string, unknown>;
  const money = (body.money ?? {}) as Record<string, unknown>;
  const counts = (body.counts ?? {}) as Record<string, unknown>;
  const signup = SIGNUP.includes(market.creator_signup as SignupState)
    ? (market.creator_signup as SignupState)
    : 'CLOSED';
  const hireOn = bool(hire.enabled);
  const base: Omit<SiteConfig, 'status'> = {
    market: {
      public: bool(market.public),
      creator_signup: signup,
      // An older API says it only through the count, which it withholds below five.
      open_deals: bool(market.public) && (bool(market.open_deals) || count(counts.live_deals) !== null),
    },
    hire: {
      enabled: hireOn,
      campaigns: hireOn && bool(hire.campaigns),
      direct: hireOn && bool(hire.direct),
      swarm: hireOn && bool(hire.swarm),
      cpm: hireOn && bool(hire.cpm),
      explore: bool(hire.explore),
    },
    money: { escrow_live: bool(money.escrow_live), online_payments: bool(money.online_payments) },
    timeline: parseTimeline(money.timeline),
    disputes: bool(body.disputes),
    verified_platforms: Array.isArray(body.verified_platforms)
      ? PLATFORMS.filter((p) => (body.verified_platforms as unknown[]).includes(p))
      : [],
    pricing: parsePricing(body.pricing),
    offers: Array.isArray(body.offers) ? body.offers.filter(isOffer) : [],
    counts: { live_deals: count(counts.live_deals), creators: count(counts.creators) },
    couriers: Array.isArray(body.couriers)
      ? KNOWN_COURIERS.filter((c) => (body.couriers as unknown[]).includes(c))
      : null,
  };
  return { ...base, status: featureStates(base, body.status) };
}

/** A count or a rate: a whole number, zero or more. */
function whole(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : null;
}

/** The named numbers of one group, or null when any is missing: half a price is no price. */
function numbers<K extends string>(value: unknown, keys: readonly K[]): Record<K, number> | null {
  if (!value || typeof value !== 'object') return null;
  const given = value as Record<string, unknown>;
  const out = {} as Record<K, number>;
  for (const key of keys) {
    const number = whole(given[key]);
    if (number === null) return null;
    out[key] = number;
  }
  return out;
}

const BENEFITS = ['sms_segments', 'auto_calls'] as const;
const BONUS = ['sms_per_1000', 'calls_per_1000', 'sms_cap', 'calls_cap'] as const;

function parsePricing(value: unknown): SitePricing | null {
  const rates = numbers(value, ['seller_fee_bps', 'creator_fee_bps', 'vat_bps'] as const);
  const given = (value ?? {}) as Record<string, Record<string, unknown> | undefined>;
  const benefits = numbers(given.benefits, BENEFITS);
  const bonus = numbers(given.ad_bonus, BONUS);
  if (!rates || !benefits || !bonus || Math.max(rates.seller_fee_bps, rates.creator_fee_bps) > 10_000) return null;
  const raw = (value ?? {}) as Record<string, unknown>;
  const now: Omit<SitePricing, 'next'> = {
    ...rates,
    since: typeof raw.effective_from === 'string' && !Number.isNaN(Date.parse(raw.effective_from)) ? raw.effective_from : null,
    // On its own: an API without it still has a whole price.
    payout_fee_bps: whole(raw.payout_fee_bps) ?? 0,
    benefits: { ...benefits, metered: given.benefits?.metered === true },
    ad_bonus: bonus,
    plans: parsePlans(raw.plans),
    packs: Array.isArray(raw.packs) ? raw.packs.filter(isPack) : [],
  };
  return { ...now, next: parseNext(raw.next, now) };
}

/** The version that waits. What an older API does not say about it stays as it is today. */
function parseNext(value: unknown, now: SitePrices): SitePricing['next'] {
  if (!value || typeof value !== 'object') return null;
  const raw = value as Record<string, unknown>;
  const fee = whole(raw.seller_fee_bps);
  if (typeof raw.effective_from !== 'string' || Number.isNaN(Date.parse(raw.effective_from)) || fee === null || fee > 10_000) return null;
  const benefits = numbers(raw.benefits, BENEFITS) ?? now.benefits;
  const metered = (raw.benefits as Record<string, unknown> | undefined)?.metered ?? raw.metered ?? now.benefits.metered;
  return {
    effective_from: raw.effective_from,
    seller_fee_bps: fee,
    creator_fee_bps: whole(raw.creator_fee_bps) ?? now.creator_fee_bps,
    payout_fee_bps: whole(raw.payout_fee_bps) ?? now.payout_fee_bps,
    benefits: { sms_segments: benefits.sms_segments, auto_calls: benefits.auto_calls, metered: metered === true },
    ad_bonus: numbers(raw.ad_bonus, BONUS) ?? now.ad_bonus,
    plans: parsePlans(raw.plans),
    packs: Array.isArray(raw.packs) ? raw.packs.filter(isPack) : now.packs,
  };
}

const PLAN_NUMBERS = ['price_monthly_paisa', 'price_yearly_paisa', 'seller_fee_bps', 'sms_segments', 'auto_calls', 'ai_parse_monthly', 'ai_helpers_monthly', 'trial_days'] as const;

/** Whole plans only: a plan with a missing number is left out rather than shown wrong. */
function parsePlans(value: unknown): Plan[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Plan => {
    if (!item || typeof item !== 'object') return false;
    const plan = item as Record<string, unknown>;
    return (
      ['free', 'starter', 'pro'].includes(plan.code as string) &&
      typeof plan.name_en === 'string' &&
      typeof plan.name_bn === 'string' &&
      typeof plan.on_sale === 'boolean' &&
      typeof plan.priority_support === 'boolean' &&
      PLAN_NUMBERS.every((key) => whole(plan[key]) !== null)
    );
  });
}

function isPack(value: unknown): value is SitePricing['packs'][number] {
  if (!value || typeof value !== 'object') return false;
  const pack = value as Record<string, unknown>;
  return (pack.kind === 'SMS' || pack.kind === 'CALLS') && typeof pack.code === 'string' && typeof pack.name_en === 'string' && typeof pack.name_bn === 'string' && whole(pack.units) !== null && whole(pack.price_paisa) !== null;
}

function isOffer(value: unknown): value is SiteOffer {
  if (!value || typeof value !== 'object') return false;
  const offer = value as Record<string, unknown>;
  return (['id', 'name_en', 'name_bn', 'rule_en', 'rule_bn', 'ends_at'] as const).every((key) => typeof offer[key] === 'string');
}

// ------------------------------------------------------------ derived states ---

export type Availability = FeatureState;

/** The four ways a seller and a creator can work together, and the state of each. */
export function workModes(c: SiteConfig): Record<'commission' | 'campaign' | 'direct' | 'swarm', Availability> {
  return { commission: c.status.commission, campaign: c.status.campaign, direct: c.status.direct, swarm: c.status.swarm };
}

/** Pricing models for paid placements. Per 1,000 views needs a platform whose views are verified. */
export function pricingModels(c: SiteConfig): Record<'flat' | 'cpm' | 'cpc' | 'delivered', Availability> {
  return { flat: c.status.flat, cpm: c.status.cpm, cpc: c.status.cpc, delivered: c.status.delivered };
}

/**
 * WP-S2: the public market (deals, storefronts, /explore) is live. The header
 * names Deals and Explore only then.
 */
export function marketLive(c: SiteConfig): boolean {
  return c.market.public && c.status.commission === 'LIVE';
}

/** Verified views, platform by platform, for the creator outcomes (WP-S2). */
export function verifiedViews(c: SiteConfig): { platform: VerifiedPlatform; state: Availability }[] {
  return (['youtube', 'facebook', 'instagram', 'tiktok'] as const).map((platform) => ({
    platform,
    state: c.status[`views_${platform}`],
  }));
}

/** Paid creator work (any hire mode) is open. */
export function paidWorkLive(c: SiteConfig): boolean {
  return c.status.campaign === 'LIVE' || c.status.direct === 'LIVE' || c.status.swarm === 'LIVE';
}

/** The protections that are COMING_SOON, for one short line under the live ones. */
export function comingSoonProtections(c: SiteConfig): { escrow: boolean; views: VerifiedPlatform[] } {
  return {
    escrow: c.status.escrow === 'COMING_SOON',
    views: (['facebook', 'instagram', 'tiktok'] as const).filter((p) => c.status[`views_${p}`] === 'COMING_SOON'),
  };
}

/**
 * Couriers to name in copy: the API's list (adapter built and its switch on).
 * Without an answer none is named; the copy says "your courier" instead.
 */
export function siteCouriers(c: SiteConfig): string[] {
  return c.couriers ?? [];
}

export type TrustKey =
  | 'delivered'
  | 'customers'
  | 'verified'
  | 'hold'
  | 'disputes'
  | 'masked'
  | 'sealed'
  | 'escrow';

/** Only the protections that are live today, in the order the site lists them. */
export function liveProtections(c: SiteConfig): TrustKey[] {
  const keys: TrustKey[] = [];
  if (c.market.public) keys.push('delivered', 'customers');
  if (c.verified_platforms.length > 0 && c.hire.enabled) keys.push('verified');
  if (c.market.public || c.hire.enabled) keys.push('hold');
  if (c.disputes) keys.push('disputes');
  if (c.market.public || c.hire.campaigns) keys.push('masked');
  if (c.hire.campaigns) keys.push('sealed');
  if (c.money.escrow_live) keys.push('escrow');
  return keys;
}

/**
 * Top-level public site routes (WP-S0 plan). None may be a workspace route:
 * `next.config.ts` redirects every `(app)` folder from the apex to the app
 * origin (checked by `tests/market.test.mjs` with the network's routes).
 */
export const SITE_PUBLIC_ROUTES = ['fees', 'sell', 'how-it-works', 'explore'] as const;

/**
 * The page code a site beacon carries (`POST /v1/public/site-events`); the
 * API stores only these codes. `/earn` lives with the network pages.
 */
export const SITE_PAGE_CODES = {
  '/': 'home',
  '/sell': 'sell',
  '/earn': 'earn',
  '/fees': 'fees',
  '/how-it-works': 'how',
  '/explore': 'explore',
} as const;

export type SitePageCode = (typeof SITE_PAGE_CODES)[keyof typeof SITE_PAGE_CODES];

export function sitePageCode(path: string): SitePageCode | null {
  return (SITE_PAGE_CODES as Record<string, SitePageCode>)[path] ?? null;
}

/**
 * WP-S2: where a role button sits on the page, sent with `cta_click`
 * (`data-cta-pos`); the API stores only these.
 */
export const CTA_POSITIONS = ['hero', 'mobile_row', 'split', 'final', 'header'] as const;
export type CtaPosition = (typeof CTA_POSITIONS)[number];

export function ctaPosition(value: string | null | undefined): CtaPosition | null {
  return (CTA_POSITIONS as readonly string[]).includes(value ?? '') ? (value as CtaPosition) : null;
}

/** The sign-up links on the workspace origin; the role is preselected there and switchable. */
export const APP_ORIGIN = 'https://app.ecomsbd.com';

/** The language of the page the link is on: the app opens in the same one (`lib/lang-param.ts`). */
export type SiteLang = 'en' | 'bn';

/** Any address in the app. Every link from the site to the app is made here, so none forgets the language. */
export function appHref(path: string, lang: SiteLang, params: Record<string, string> = {}): string {
  return `${APP_ORIGIN}${path}?${new URLSearchParams({ ...params, lang }).toString()}`;
}

/** Without a role the sign-up page asks for it first. */
export function signupHref(role: 'seller' | 'creator' | null, lang: SiteLang, next?: string): string {
  return appHref('/signup', lang, { ...(role ? { as: role } : {}), ...(next ? { next } : {}) });
}

export const loginHref = (lang: SiteLang): string => appHref('/sign-in', lang);

// ------------------------------------------------- creator directory ---

export const DIRECTORY_SORTS = ['level', 'rising'] as const;
export const DIRECTORY_PLATFORMS = ['youtube', 'facebook', 'instagram', 'tiktok'] as const;
export type DirectorySort = (typeof DIRECTORY_SORTS)[number];
export type DirectoryPlatform = (typeof DIRECTORY_PLATFORMS)[number];
export const DIRECTORY_PAGE = 24;

export interface DirectoryQuery {
  sort: DirectorySort;
  niche: string | null;
  platform: DirectoryPlatform | null;
  offset: number;
}

/** Read `/explore`'s query string, dropping anything the API would refuse. */
export function directoryQuery(search: Record<string, string | string[] | undefined>): DirectoryQuery {
  const one = (key: string) => {
    const value = search[key];
    return (Array.isArray(value) ? value[0] : value) ?? '';
  };
  const sort = one('sort');
  const platform = one('platform');
  const niche = one('niche').trim().slice(0, 40);
  const offset = Number.parseInt(one('offset'), 10);
  return {
    sort: (DIRECTORY_SORTS as readonly string[]).includes(sort) ? (sort as DirectorySort) : 'level',
    niche: /^[a-z0-9-]+$/.test(niche) ? niche : null,
    platform: (DIRECTORY_PLATFORMS as readonly string[]).includes(platform) ? (platform as DirectoryPlatform) : null,
    offset: Number.isFinite(offset) && offset > 0 ? Math.min(offset, 960) : 0,
  };
}

/** A creator's sign-up link; an invite (`?ref=`) travels to the Studio (WP-M6.3). */
export function creatorSignupHref(lang: SiteLang, ref?: string | null): string {
  return signupHref('creator', lang, studioHref('', ref));
}

/**
 * "Request access" for an EARLY_ACCESS seller feature: sign up (or sign in) as
 * a seller, then Seller Home records the request (`POST /v1/early-access`).
 */
export function requestAccessHref(feature: FeatureKey, lang: SiteLang): string {
  return signupHref('seller', lang, `/home?access=${feature}`);
}
