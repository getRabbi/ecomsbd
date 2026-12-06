/**
 * The visitor's address on the web Worker (V5 WP-M7.1 follow-up D3).
 *
 * Cloudflare sets `CF-Connecting-IP` on every request it proxies, and a visitor
 * cannot override it. Without it (a local or preview host) the rightmost
 * `X-Forwarded-For` entry is the one the nearest proxy appended; the leftmost
 * entries are whatever the visitor sent, so they are never used.
 */
export function visitorAddress(headers: { get(name: string): string | null }): string | null {
  const cloudflare = headers.get('cf-connecting-ip')?.trim();
  if (cloudflare) return cloudflare.slice(0, 64);
  const entries = (headers.get('x-forwarded-for') ?? '')
    .split(',')
    .map((entry) => entry.trim())
    .filter(Boolean);
  const nearest = entries.at(-1);
  return nearest ? nearest.slice(0, 64) : null;
}

/** The order form's fields the Worker forwards; anything else the browser sends is dropped. */
export const LANDING_FIELDS = ['link_code', 'name', 'phone', 'address', 'district', 'items', 'note', 'hp'] as const;

/** Largest form body the Worker forwards (the API's own limits are smaller per field). */
export const LANDING_MAX_BYTES = 4096;

/** Pick the known form fields from a parsed body, or `null` when it is not a JSON object. */
export function landingForm(parsed: unknown): Record<string, unknown> | null {
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
  const source = parsed as Record<string, unknown>;
  const form: Record<string, unknown> = {};
  for (const field of LANDING_FIELDS) {
    if (field in source) form[field] = source[field];
  }
  return form;
}
