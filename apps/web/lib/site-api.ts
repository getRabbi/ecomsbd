import { config } from './config';
import type { DealCard } from './network';
import { parseSiteConfig, SITE_CONFIG_OFF, type SiteConfig } from './site-config';

/**
 * Server-side reads for the public site (WP-S1). `no-store`: there is no ISR on
 * this Cloudflare plan; the page responses carry `Cache-Control: public,
 * s-maxage=60` (`next.config.ts`), so the edge caches the HTML instead. Every
 * read fails closed: an unreachable API means "nothing is live".
 */

async function getJson(path: string): Promise<unknown> {
  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    cache: 'no-store',
    headers: { accept: 'application/json' },
    signal: AbortSignal.timeout(2500),
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

export async function getSiteConfig(): Promise<SiteConfig> {
  try {
    return parseSiteConfig(await getJson('/public/site-config'));
  } catch {
    return SITE_CONFIG_OFF;
  }
}

/** A creator on the public directory: published channel profiles only. */
export interface PublicCreator {
  handle: string;
  display_name: string;
  avatar_urls: string[];
  niches: string[];
  level: number;
  stats: { platform: string; followers?: number | null; median_views?: number | null; verified?: boolean }[];
  rate_from_paisa: number | null;
  badges: string[];
}

/** The home's live strips. Asked for only when the public market is on. */
export async function getLiveStrips(): Promise<{ deals: DealCard[]; creators: PublicCreator[] }> {
  const [deals, creators] = await Promise.all([
    getJson('/public/market/deals?sort=commission&limit=4').then(
      (body) => ((body as { items?: DealCard[] }).items ?? []).slice(0, 4),
      () => [] as DealCard[],
    ),
    getJson('/public/market/creators?sort=rising&limit=4').then(
      (body) => ((body as { items?: PublicCreator[] }).items ?? []).slice(0, 4),
      () => [] as PublicCreator[],
    ),
  ]);
  return { deals, creators };
}
