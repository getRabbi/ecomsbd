/**
 * WP-S1: what the public site may say is live, from `GET /v1/public/site-config`.
 *
 * Every section of ecomsbd.com renders from this answer. A feature that is off
 * is shown as "Coming soon" or not at all, so the site can never promise more
 * than the API serves. The API answers from its flags, settings and plan
 * catalogue and caches the answer for 60 s; the pages are edge-cached for the
 * same time (`next.config.ts`), so this is called once a minute at most.
 */

export type SignupState = 'OPEN' | 'ALLOWLIST' | 'CLOSED';
export type VerifiedPlatform = 'youtube' | 'facebook' | 'instagram' | 'tiktok';
export type PlanCode = 'free' | 'starter' | 'pro';

export interface SitePlan {
  code: PlanCode;
  name: string;
  monthly_price_paisa: number;
  /** A few entitlement values; `-1` means unlimited (the catalogue's UNLIMITED). */
  limits: {
    orders_monthly: number;
    courier_accounts: number;
    sms_segments_monthly: number;
    team_members: number;
    hire_active_campaigns: number;
    hire_swarm: boolean;
  };
}

export interface SiteFees {
  /** The platform fee on a commission, charged to the seller, by plan (basis points). */
  market_seller_bps: Record<PlanCode, number>;
  /** A launch offer on that fee, when one is configured and not over. */
  market_promo: { bps: number; until: string } | null;
  /** Hire fees by the seller's plan, and the creator's fee on a hire. */
  hire_seller_bps: Record<PlanCode, number>;
  hire_creator_bps: number;
  /** Creators pay nothing on commission deals (V5 §3.8). */
  market_creator_bps: number;
}

export interface SiteConfig {
  market: {
    /** The public network: /deals, storefronts, /go links. */
    public: boolean;
    creator_signup: SignupState;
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
  };
  disputes: boolean;
  /** Platforms whose views ecomsbd reads from the platform's own API. */
  verified_platforms: VerifiedPlatform[];
  fees: SiteFees | null;
  plans: SitePlan[];
  /** Real counts, already withheld by the API below k = 5. */
  counts: { live_deals: number | null; creators: number | null };
}

/** The answer when the API cannot be reached: nothing is claimed. */
export const SITE_CONFIG_OFF: SiteConfig = {
  market: { public: false, creator_signup: 'CLOSED' },
  hire: { enabled: false, campaigns: false, direct: false, swarm: false, cpm: false, explore: false },
  money: { escrow_live: false },
  disputes: false,
  verified_platforms: [],
  fees: null,
  plans: [],
  counts: { live_deals: null, creators: null },
};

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
  return {
    market: { public: bool(market.public), creator_signup: signup },
    hire: {
      enabled: hireOn,
      campaigns: hireOn && bool(hire.campaigns),
      direct: hireOn && bool(hire.direct),
      swarm: hireOn && bool(hire.swarm),
      cpm: hireOn && bool(hire.cpm),
      explore: bool(hire.explore),
    },
    money: { escrow_live: bool(money.escrow_live) },
    disputes: bool(body.disputes),
    verified_platforms: Array.isArray(body.verified_platforms)
      ? PLATFORMS.filter((p) => (body.verified_platforms as unknown[]).includes(p))
      : [],
    fees: parseFees(body.fees),
    plans: Array.isArray(body.plans) ? body.plans.filter(isPlan) : [],
    counts: { live_deals: count(counts.live_deals), creators: count(counts.creators) },
  };
}

function isBpsTable(value: unknown): value is Record<PlanCode, number> {
  if (!value || typeof value !== 'object') return false;
  const table = value as Record<string, unknown>;
  return (['free', 'starter', 'pro'] as const).every(
    (code) => typeof table[code] === 'number' && (table[code] as number) >= 0 && (table[code] as number) <= 10_000,
  );
}

function parseFees(value: unknown): SiteFees | null {
  if (!value || typeof value !== 'object') return null;
  const fees = value as Record<string, unknown>;
  if (!isBpsTable(fees.market_seller_bps) || !isBpsTable(fees.hire_seller_bps)) return null;
  if (typeof fees.hire_creator_bps !== 'number') return null;
  const promo = fees.market_promo as { bps?: unknown; until?: unknown } | null | undefined;
  return {
    market_seller_bps: fees.market_seller_bps,
    hire_seller_bps: fees.hire_seller_bps,
    hire_creator_bps: fees.hire_creator_bps,
    market_creator_bps: typeof fees.market_creator_bps === 'number' ? fees.market_creator_bps : 0,
    market_promo:
      promo && typeof promo.bps === 'number' && typeof promo.until === 'string'
        ? { bps: promo.bps, until: promo.until }
        : null,
  };
}

function isPlan(value: unknown): value is SitePlan {
  if (!value || typeof value !== 'object') return false;
  const plan = value as Record<string, unknown>;
  return (
    (plan.code === 'free' || plan.code === 'starter' || plan.code === 'pro') &&
    typeof plan.name === 'string' &&
    typeof plan.monthly_price_paisa === 'number' &&
    !!plan.limits &&
    typeof plan.limits === 'object'
  );
}

// ------------------------------------------------------------ derived states ---

export type Availability = 'live' | 'soon';

/** The four ways a seller and a creator can work together, and whether each is open. */
export function workModes(c: SiteConfig): Record<'commission' | 'campaign' | 'direct' | 'swarm', Availability> {
  return {
    commission: c.market.public ? 'live' : 'soon',
    campaign: c.hire.campaigns ? 'live' : 'soon',
    direct: c.hire.direct ? 'live' : 'soon',
    swarm: c.hire.swarm ? 'live' : 'soon',
  };
}

/** Pricing models for paid placements. Per 1,000 views needs a platform whose views are verified. */
export function pricingModels(c: SiteConfig): Record<'flat' | 'cpm' | 'cpc' | 'delivered', Availability> {
  return {
    flat: c.hire.enabled ? 'live' : 'soon',
    cpm: c.hire.cpm && c.verified_platforms.length > 0 ? 'live' : 'soon',
    cpc: c.hire.enabled ? 'live' : 'soon',
    delivered: c.market.public ? 'live' : 'soon',
  };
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

/** The sign-up links on the workspace origin; the role is preselected there and switchable. */
export const APP_ORIGIN = 'https://app.ecomsbd.com';

export function signupHref(role: 'seller' | 'creator', next?: string): string {
  const params = new URLSearchParams({ as: role });
  if (next) params.set('next', next);
  return `${APP_ORIGIN}/signup?${params.toString()}`;
}

export const loginHref = `${APP_ORIGIN}/sign-in`;
