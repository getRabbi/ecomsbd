import { config } from './config';
import { visitorAddress } from './visitor';

export { landingForm, LANDING_MAX_BYTES, visitorAddress } from './visitor';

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

export type PublicResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number };

function linkKey(): string | null {
  const key = process.env.MARKET_LINK_HMAC_KEY;
  return key && key.length >= 32 ? key : null;
}

/** `t=<unix seconds>,v1=<hex HMAC-SHA256 of "{t}.{message}">`, the API's format. */
export async function signature(key: string, message: string, now = Date.now()): Promise<string> {
  const timestamp = Math.floor(now / 1000);
  const encoder = new TextEncoder();
  const cryptoKey = await crypto.subtle.importKey(
    'raw',
    encoder.encode(key),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign'],
  );
  const mac = await crypto.subtle.sign('HMAC', cryptoKey, encoder.encode(`${timestamp}.${message}`));
  const hex = [...new Uint8Array(mac)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
  return `t=${timestamp},v1=${hex}`;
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

export interface GoVisitor {
  ip: string;
  ua: string | null;
  referrer: string | null;
  vid: string | null;
}

export interface GoResult {
  kind: 'REDIRECT' | 'FALLBACK' | 'NOT_FOUND';
  url: string | null;
  handle: string | null;
  promo_code: string | null;
}

/** One signed call per `/go` click: the API records it and says where to go. */
export async function resolveGo(code: string, visitor: GoVisitor): Promise<PublicResult<GoResult>> {
  const key = linkKey();
  if (!key || !/^[0-9A-Za-z-]{1,16}$/.test(code)) {
    return { ok: false, status: key ? 404 : 503 };
  }
  const body = JSON.stringify(visitor);
  try {
    const response = await call(`/go/${code}`, '', {
      method: 'POST',
      body,
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
        'x-market-signature': await signature(key, `go.${code}.${body}`),
      },
    });
    if (!response.ok) {
      return { ok: false, status: response.status };
    }
    return { ok: true, data: (await response.json()) as GoResult };
  } catch {
    return { ok: false, status: 503 };
  }
}

export interface LandingResult {
  status: number;
  body: unknown;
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
  const key = linkKey();
  if (!key) {
    return { status: 503, body: null };
  }
  const body = JSON.stringify({ ...form, listing_slug: slug, ip });
  try {
    const response = await call('/landing-orders', '', {
      method: 'POST',
      body,
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
        'x-market-signature': await signature(key, `landing.${body}`),
      },
    });
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    return { status: response.status, body: payload };
  } catch {
    return { status: 503, body: null };
  }
}

/** Where a `/go` result sends the visitor (relative paths stay on ecomsbd.com). */
export function goTarget(result: PublicResult<GoResult>): string {
  if (!result.ok || result.data.kind === 'NOT_FOUND' || !result.data.url) {
    return '/deals';
  }
  const { kind, url, promo_code: promo } = result.data;
  if (kind === 'FALLBACK' && promo && url.startsWith('/')) {
    return `${url}?code=${encodeURIComponent(promo)}`;
  }
  if (url.startsWith('/') || url.startsWith('https://wa.me/') || url.startsWith('https://m.me/')) {
    return url;
  }
  return '/deals';
}
