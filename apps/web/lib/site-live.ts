import { paidWorkLive, type Availability, type FeatureKey, type SiteConfig } from './site-config.ts';

/**
 * WP "Static public site": the pure parts of `components/site/live.tsx`, kept
 * apart so the static page's live update stays small (no `lib/network` copy
 * tables in the browser) and testable.
 */

/** The live status of what a badge names (`paid_work` = any hire mode). */
export function liveStatus(config: SiteConfig, feature: string, fallback: Availability): Availability {
  if (feature === 'paid_work') return paidWorkLive(config) ? 'LIVE' : 'EARLY_ACCESS';
  return config.status[feature as FeatureKey] ?? fallback;
}

/** Basis points as the site writes them: `lib/network.ts` `percent`, without its imports. */
export function percentText(bps: number, locale: 'en' | 'bn'): string {
  const value = bps / 100;
  const text = Number.isInteger(value) ? String(value) : value.toFixed(1);
  return `${locale === 'bn' ? text.replace(/[0-9]/g, (digit) => '০১২৩৪৫৬৭৮৯'[Number(digit)] ?? digit) : text}%`;
}
