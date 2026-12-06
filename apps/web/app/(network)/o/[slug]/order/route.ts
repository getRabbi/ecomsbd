import { NextResponse, type NextRequest } from 'next/server';

import { LANDING_MAX_BYTES, landingForm, postLandingOrder, visitorAddress } from '@/lib/network-api';

/**
 * `ecomsbd.com/o/{slug}/order` (V5 WP-M7.1 follow-up D3): the one-screen order
 * form posts here, not to the API. This route keeps only the form's fields,
 * adds the visitor's `CF-Connecting-IP`, signs the whole body with
 * `MARKET_LINK_HMAC_KEY` (as `/go` does) and makes one call. The API refuses
 * unsigned landing posts and rate-limits on the signed address, so a forged
 * `X-Forwarded-For` buys nothing. Never cached.
 */
export async function POST(request: NextRequest, ctx: { params: Promise<{ slug: string }> }) {
  const { slug } = await ctx.params;
  const text = await request.text();
  if (slug.length < 3 || slug.length > 80 || text.length > LANDING_MAX_BYTES) {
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
  const result = await postLandingOrder(slug, form, visitorAddress(request.headers) ?? '0.0.0.0');
  return answer(result.status, result.body ?? { ok: false });
}

function answer(status: number, body: unknown) {
  return NextResponse.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}
