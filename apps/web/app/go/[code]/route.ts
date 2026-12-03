import { NextResponse, type NextRequest } from 'next/server';

import { goTarget, resolveGo } from '@/lib/network-api';

/**
 * `ecomsbd.com/go/{code}` (V5 WP-M2.3, spec §5.2): one signed API call, then a
 * 302 to the seller's destination (order form, WhatsApp or Messenger), or the
 * creator's storefront with the promo code when the link is off. Never cached.
 *
 * The visitor's address and user agent travel inside the HMAC-signed request;
 * the API stores only hashes. `mkt_vid` is a first-party visitor id so repeat
 * clicks of one person can be told apart (hashed by the API).
 */
export async function GET(request: NextRequest, ctx: { params: Promise<{ code: string }> }) {
  const { code } = await ctx.params;
  const vid = request.cookies.get('mkt_vid')?.value ?? crypto.randomUUID();
  const forwarded = request.headers.get('x-forwarded-for')?.split(',')[0]?.trim();
  const result = await resolveGo(code, {
    ip: request.headers.get('cf-connecting-ip') ?? forwarded ?? '0.0.0.0',
    ua: request.headers.get('user-agent'),
    referrer: request.headers.get('referer'),
    vid,
  });
  const response = NextResponse.redirect(new URL(goTarget(result), request.url), 302);
  response.headers.set('Cache-Control', 'no-store');
  response.cookies.set('mkt_vid', vid, {
    maxAge: 60 * 60 * 24 * 365,
    sameSite: 'lax',
    secure: true,
    httpOnly: true,
    path: '/go',
  });
  return response;
}
