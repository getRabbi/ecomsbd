/**
 * Browsers revalidate app pages instead of serving an old build's copy.
 *
 * Next.js sends prerendered pages and their RSC payloads with
 * `s-maxage=31536000, stale-while-revalidate=2592000` and no `max-age`.
 * Nothing between the browser and the Worker caches them (OpenNext reads
 * prerenders from static assets), but Chrome applies `stale-while-revalidate`
 * to its own cache: after a release it answers a navigation with the previous
 * build's payload, the build ids differ and Next reloads the whole page, once
 * per page and release (found while measuring Q-10, 2026-12-18).
 *
 * Such responses get `public, max-age=0, must-revalidate`, as the static site
 * already sends. Responses that are already uncacheable (`no-store`,
 * `private`) or say nothing are left alone, and `/_next/static/*` never
 * reaches the Worker, so its immutable caching stays.
 */
export const REVALIDATE = 'public, max-age=0, must-revalidate';

export function browserRevalidates(response: Response): Response {
  const cacheControl = response.headers.get('Cache-Control');
  if (!cacheControl) return response;
  if (/no-store|private/i.test(cacheControl)) return response;
  if (!/stale-while-revalidate|s-maxage/i.test(cacheControl)) return response;
  const out = new Response(response.body, response);
  out.headers.set('Cache-Control', REVALIDATE);
  return out;
}
