import { connection } from 'next/server';

import { config } from './config';
import type { Category, DealCard } from './network';
import { DIRECTORY_PAGE, parseSiteConfig, SITE_CONFIG_OFF, type DirectoryQuery, type SiteConfig } from './site-config';
import { buildSiteConfig, STATIC_SITE } from './site-static';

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

/**
 * Marks a page as rendered per request (and edge-cached). The static site
 * export renders it once, at build time, from the build's config instead.
 */
export async function perRequest(): Promise<void> {
  if (!STATIC_SITE) await connection();
}

export async function getSiteConfig(): Promise<SiteConfig> {
  if (STATIC_SITE) return buildSiteConfig();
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

/** One page of the public creator directory, or null when it does not answer. */
export async function getDirectory(
  query: DirectoryQuery,
): Promise<{ items: PublicCreator[]; next_offset: number | null } | null> {
  const params = new URLSearchParams({ sort: query.sort, limit: String(DIRECTORY_PAGE), offset: String(query.offset) });
  if (query.niche) params.set('niche', query.niche);
  if (query.platform) params.set('platform', query.platform);
  try {
    const body = (await getJson(`/public/market/creators?${params.toString()}`)) as {
      items?: PublicCreator[];
      next_offset?: number | null;
    };
    return { items: body.items ?? [], next_offset: body.next_offset ?? null };
  } catch {
    return null;
  }
}

/** The niche names for the directory filter (the deal categories). */
export async function getCategories(): Promise<Category[]> {
  try {
    return ((await getJson('/public/market/categories')) as { items?: Category[] }).items ?? [];
  } catch {
    return [];
  }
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
