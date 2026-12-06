import { config } from './config';

/**
 * Server-side reads of the public market API for the ecomsbd.com pages.
 *
 * `no-store`: there is no ISR on this Cloudflare plan (spec §1.7); the page
 * responses themselves carry `Cache-Control: public, s-maxage=60,
 * stale-while-revalidate=300` (next.config.ts), so the edge caches the HTML.
 */

export type PublicResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number };

export async function publicGet<T>(path: string, query = ''): Promise<PublicResult<T>> {
  try {
    const response = await fetch(`${config.apiBaseUrl}/public/market${path}${query}`, {
      cache: 'no-store',
      headers: { accept: 'application/json' },
    });
    if (!response.ok) {
      return { ok: false, status: response.status };
    }
    return { ok: true, data: (await response.json()) as T };
  } catch {
    return { ok: false, status: 503 };
  }
}
