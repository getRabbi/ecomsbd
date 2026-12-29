import { writeHundredths } from './numbers.ts';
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

/**
 * A sentence that changes once creators pay a fee on withdrawals: `free` while there is
 * none, `fee` with the rate as `{payout}`. The other values are filled in both.
 */
export interface PayoutWords {
  free: string;
  fee: string;
  bps: number;
  locale: 'en' | 'bn';
  values?: Record<string, string>;
}

export function payoutText({ free, fee, bps, locale, values = {} }: PayoutWords): string {
  const all: Record<string, string> = { ...values, payout: percentText(bps, locale) };
  return (bps ? fee : free).replace(/\{(\w+)\}/g, (_all, key: string) => all[key] ?? '');
}

/** Basis points as the site writes them: `lib/network.ts` `percent`, without its imports. */
export function percentText(bps: number, locale: 'en' | 'bn'): string {
  const text = writeHundredths(bps);
  return `${locale === 'bn' ? text.replace(/[0-9]/g, (digit) => '০১২৩৪৫৬৭৮৯'[Number(digit)] ?? digit) : text}%`;
}
