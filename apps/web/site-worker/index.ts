/**
 * The `ecomsbd-site` Worker (WP "Static public site"): ecomsbd.com as static
 * assets, plus the two requests that need a server. Plain TypeScript, no
 * Next.js, so each costs a millisecond or two of CPU on the Workers Free plan.
 *
 * Static assets are matched first (`wrangler.site.jsonc`); only these paths
 * run this script (`run_worker_first`):
 *
 * - `GET /go/{code}`: one HMAC-signed call to the API, then a 302 to where it
 *   says (the seller's order form, WhatsApp or Messenger), or the creator's
 *   storefront with the promo code (V5 WP-M2.3);
 * - `POST /o/{slug}/order`: the order form's fields, signed together with the
 *   visitor's `CF-Connecting-IP`, forwarded to the API (WP-M7.1 follow-up D3).
 *
 * Anything else that reaches it is handed to the static assets.
 */

import {
  GO_CODE,
  goTarget,
  landingSlugOk,
  postLandingOrderWith,
  resolveGoWith,
  usableKey,
} from '../lib/market-link.ts';
import { landingForm, LANDING_MAX_BYTES, visitorAddress } from '../lib/visitor.ts';

export interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  /** The API base, e.g. `https://api.ecomsbd.com/v1` (a plain var). */
  API_BASE_URL: string;
  /** `wrangler secret put MARKET_LINK_HMAC_KEY --config wrangler.site.jsonc`. */
  MARKET_LINK_HMAC_KEY?: string;
}

const GO_PATH = /^\/go\/([^/]+)\/?$/;
const ORDER_PATH = /^\/o\/([^/]+)\/order\/?$/;
const VISITOR_COOKIE = 'mkt_vid';
const YEAR = 60 * 60 * 24 * 365;

function cookie(request: Request, name: string): string | null {
  for (const part of (request.headers.get('cookie') ?? '').split(';')) {
    const [key, ...rest] = part.trim().split('=');
    if (key === name) return rest.join('=') || null;
  }
  return null;
}

function decoded(segment: string): string | null {
  try {
    return decodeURIComponent(segment);
  } catch {
    return null;
  }
}

export async function go(request: Request, env: Env, code: string): Promise<Response> {
  // `mkt_vid`: a first-party visitor id, so one person's repeat clicks can be told apart (the API hashes it).
  const vid = cookie(request, VISITOR_COOKIE) ?? crypto.randomUUID();
  const result = GO_CODE.test(code)
    ? await resolveGoWith(env.API_BASE_URL, usableKey(env.MARKET_LINK_HMAC_KEY), code, {
        // CF-Connecting-IP; never the leftmost X-Forwarded-For entry (WP-M7.1 D3).
        ip: visitorAddress(request.headers) ?? '0.0.0.0',
        ua: request.headers.get('user-agent'),
        referrer: request.headers.get('referer'),
        vid,
      })
    : ({ ok: false, status: 404 } as const);
  const headers = new Headers({
    Location: new URL(goTarget(result), request.url).toString(),
    'Cache-Control': 'no-store',
  });
  headers.append(
    'Set-Cookie',
    `${VISITOR_COOKIE}=${vid}; Path=/go; Max-Age=${YEAR}; Secure; HttpOnly; SameSite=Lax`,
  );
  return new Response(null, { status: 302, headers });
}

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

export async function order(request: Request, env: Env, slug: string): Promise<Response> {
  const text = await request.text();
  if (!landingSlugOk(slug) || text.length > LANDING_MAX_BYTES) {
    return answer(400, { ok: false });
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return answer(400, { ok: false });
  }
  const form = landingForm(parsed);
  if (!form) {
    return answer(400, { ok: false });
  }
  const result = await postLandingOrderWith(
    env.API_BASE_URL,
    usableKey(env.MARKET_LINK_HMAC_KEY),
    slug,
    form,
    visitorAddress(request.headers) ?? '0.0.0.0',
  );
  return answer(result.status, result.body ?? { ok: false });
}

const worker = {
  async fetch(request: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(request.url);
    const goMatch = GO_PATH.exec(pathname);
    if (goMatch) {
      if (request.method !== 'GET' && request.method !== 'HEAD') return new Response(null, { status: 405, headers: { Allow: 'GET, HEAD' } });
      return go(request, env, decoded(goMatch[1] ?? '') ?? '');
    }
    const orderMatch = ORDER_PATH.exec(pathname);
    if (orderMatch) {
      if (request.method !== 'POST') return new Response(null, { status: 405, headers: { Allow: 'POST' } });
      return order(request, env, decoded(orderMatch[1] ?? '') ?? '');
    }
    return env.ASSETS.fetch(request);
  },
};

export default worker;
