import { payoutText } from './site-live.ts';
import { FEATURE_KEYS, parseSiteConfig, type FeatureKey, type FeatureState, type SiteConfig } from './site-config.ts';

/**
 * WP "Static public site": ecomsbd.com is prerendered to static HTML
 * (`SITE_BUILD=static`, `scripts/site-build.mjs`) and served by the
 * `ecomsbd-site` Worker from static assets, so a page view costs no Worker CPU.
 *
 * The HTML says only what is safe to say until the browser has asked the API:
 * every LIVE status shows as EARLY_ACCESS, creator sign-up as closed ("Request
 * early access"), the public market as off, escrow as not live. Prices, offers
 * and couriers are the ones the API answered at build time. After load, the live
 * parts (status badges, the creator button, fee numbers) update from
 * `/v1/public/site-config` (`components/site/live.tsx`) in space reserved for
 * them. Anything else the flags change (the public market's pages and nav,
 * escrow copy, the FAQ's sign-up answer) changes with the next build.
 */

/** True while `next build` runs as the static site export. */
export const STATIC_SITE = process.env.SITE_BUILD === 'static';

/**
 * E9: `/deals` is for search only while there is a live deal to show. The build script counts
 * them (`SITE_LIVE_DEALS`), so the sitemap, the page's robots tag and its header change together,
 * by themselves, with the next build.
 */
export const DEALS_LISTED = STATIC_SITE && process.env.SITE_LIVE_DEALS === '1';

/** The most the HTML may claim, whatever the API says at build time. */
export function conservative(config: SiteConfig): SiteConfig {
  const status = {} as Record<FeatureKey, FeatureState>;
  for (const key of FEATURE_KEYS) {
    status[key] = config.status[key] === 'LIVE' ? 'EARLY_ACCESS' : config.status[key];
  }
  return {
    ...config,
    market: { public: false, creator_signup: 'CLOSED', open_deals: false },
    money: { escrow_live: false, online_payments: false },
    counts: { live_deals: null, creators: null },
    status,
  };
}

/**
 * The build's site config: the API's answer the build script saved in
 * `SITE_BUILD_CONFIG` (JSON), made conservative. Without one, nothing is claimed.
 */
export function buildSiteConfig(raw = process.env.SITE_BUILD_CONFIG): SiteConfig {
  let parsed: unknown = null;
  try {
    parsed = raw ? JSON.parse(raw) : null;
  } catch {
    parsed = null;
  }
  return conservative(parseSiteConfig(parsed));
}

/** The moment this HTML is made: a page's first render shows the prices of that moment. */
export function renderedAt(): number {
  return Date.now();
}

/** A page's head: the description that tells of the withdrawal fee once the build's config has one. */
export function payoutMeta<M extends { description: string }>(meta: M, fee: string, locale: 'en' | 'bn', config = buildSiteConfig()): M {
  return { ...meta, description: payoutText({ free: meta.description, fee, locale, bps: config.pricing?.payout_fee_bps ?? 0 }) };
}
