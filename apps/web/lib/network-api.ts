import { config } from './config';
import {
  postLandingOrderWith,
  resolveGoWith,
  signature,
  usableKey,
  type GoResult,
  type GoVisitor,
  type LandingResult,
  type PublicResult,
} from './market-link';
import { visitorAddress } from './visitor';

export { landingForm, LANDING_MAX_BYTES, visitorAddress } from './visitor';
export { goTarget, signature, type GoResult, type GoVisitor, type LandingResult, type PublicResult } from './market-link';

/**
 * Server-side calls to the public market API for the ecomsbd.com pages.
 *
 * `no-store`: there is no ISR on this Cloudflare plan (spec §1.7); the page
 * responses themselves carry `Cache-Control: public, s-maxage=60,
 * stale-while-revalidate=300` (next.config.ts), so the edge caches the HTML.
 *
 * WP-M2.3: two signed extras, both keyed by `MARKET_LINK_HMAC_KEY` — a Worker
 * secret (`wrangler secret put`), never a `NEXT_PUBLIC_*` value, so it is read
 * only here, on the server:
 *
 * * `/go/{code}` is resolved with one signed POST carrying the visitor's
 *   address, user agent, referrer and visitor cookie;
 * * page reads may forward the visitor's address, signed, so the API rate-limits
 *   per visitor instead of per Cloudflare address;
 * * WP-M7.1 follow-up D3: the order form posts to `/o/{slug}/order` here, and
 *   this signs the form with `CF-Connecting-IP` inside the body. The API takes
 *   landing orders only this way (an unsigned post is refused with 403) and
 *   limits them per signed address, whatever `X-Forwarded-For` says.
 */

function linkKey(): string | null {
  return usableKey(process.env.MARKET_LINK_HMAC_KEY);
}

async function call(path: string, query: string, init: RequestInit): Promise<Response> {
  return fetch(`${config.apiBaseUrl}/public/market${path}${query}`, { cache: 'no-store', ...init });
}

/** The visitor's address as Cloudflare saw it, signed for the API's rate limit. */
async function clientHeaders(): Promise<Record<string, string>> {
  const key = linkKey();
  if (!key) return {};
  try {
    const { headers } = await import('next/headers');
    const incoming = await headers();
    const address = visitorAddress(incoming);
    if (!address) return {};
    return {
      'x-market-client-ip': address,
      'x-market-client-signature': await signature(key, `client.${address}`),
    };
  } catch {
    return {};
  }
}

export async function publicGet<T>(path: string, query = ''): Promise<PublicResult<T>> {
  try {
    const response = await call(path, query, {
      headers: { accept: 'application/json', ...(await clientHeaders()) },
    });
    if (!response.ok) {
      return { ok: false, status: response.status };
    }
    return { ok: true, data: (await response.json()) as T };
  } catch {
    return { ok: false, status: 503 };
  }
}

/** One signed call per `/go` click: the API records it and says where to go. */
export async function resolveGo(code: string, visitor: GoVisitor): Promise<PublicResult<GoResult>> {
  return resolveGoWith(config.apiBaseUrl, linkKey(), code, visitor);
}

/**
 * One signed POST per order-form submission: the form, the listing from the
 * URL and the visitor's address, all inside the HMAC (`landing.{body}`).
 */
export async function postLandingOrder(
  slug: string,
  form: Record<string, unknown>,
  ip: string,
): Promise<LandingResult> {
  return postLandingOrderWith(config.apiBaseUrl, linkKey(), slug, form, ip);
}
