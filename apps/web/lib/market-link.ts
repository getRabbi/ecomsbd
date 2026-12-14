/**
 * The two signed calls behind ecomsbd.com's `/go/{code}` and the order form's
 * POST (V5 WP-M2.3, WP-M7.1 follow-up D3), with no dependency on Next.js: the
 * Next worker (`lib/network-api.ts`) and the static site's Worker
 * (`site-worker/index.ts`) make them the same way.
 *
 * Both are keyed by `MARKET_LINK_HMAC_KEY` (a Worker secret, never a
 * `NEXT_PUBLIC_*` value). The API refuses an unsigned `/go` or landing post and
 * rate-limits on the signed visitor address, so a forged `X-Forwarded-For`
 * buys nothing.
 */

export type PublicResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number };

/** The key when it is long enough to be one, else null (the caller answers 503). */
export function usableKey(key: string | undefined | null): string | null {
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

/** A `/go` code as the API issues them. */
export const GO_CODE = /^[0-9A-Za-z-]{1,16}$/;

/** One signed call per `/go` click: the API records it and says where to go. */
export async function resolveGoWith(
  apiBase: string,
  key: string | null,
  code: string,
  visitor: GoVisitor,
): Promise<PublicResult<GoResult>> {
  if (!key || !GO_CODE.test(code)) {
    return { ok: false, status: key ? 404 : 503 };
  }
  const body = JSON.stringify(visitor);
  try {
    const response = await fetch(`${apiBase}/public/market/go/${code}`, {
      method: 'POST',
      cache: 'no-store',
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
export async function postLandingOrderWith(
  apiBase: string,
  key: string | null,
  slug: string,
  form: Record<string, unknown>,
  ip: string,
): Promise<LandingResult> {
  if (!key) {
    return { status: 503, body: null };
  }
  const body = JSON.stringify({ ...form, listing_slug: slug, ip });
  try {
    const response = await fetch(`${apiBase}/public/market/landing-orders`, {
      method: 'POST',
      cache: 'no-store',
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
  const local = url.startsWith('/') && !url.startsWith('//') && !url.startsWith('/\\');
  if (local || url.startsWith('https://wa.me/') || url.startsWith('https://m.me/')) {
    return url;
  }
  // Listings B6: a WEBSITE deal sends buyers to the shop's own https page (checked on save).
  if (kind === 'REDIRECT' && /^https:\/\/[a-z0-9.-]+\.[a-z]{2,}(?::\d{2,5})?(?:[/?#]\S*)?$/i.test(url)) {
    return url;
  }
  return '/deals';
}

/** The order form's slug as the route accepts it. */
export function landingSlugOk(slug: string): boolean {
  return slug.length >= 3 && slug.length <= 80;
}
