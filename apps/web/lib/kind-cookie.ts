/**
 * D7: the one thing ecomsbd.com knows about a visitor who is logged in to app.ecomsbd.com:
 * whether they have a shop or a studio, so its menu bar can offer "Open my shop" instead of
 * "Log in". The cookie holds that word and nothing else; the app writes it after login and
 * deletes it at logout, the site only reads it (`components/site/Motion.tsx`).
 */
export const KIND_COOKIE = 'eb_kind';
const DAYS_30 = 30 * 24 * 60 * 60;

export function kindCookie(kind: 'SELLER' | 'CREATOR' | null, host: string): string {
  // Both hosts are under ecomsbd.com; a local or test address keeps it to itself.
  const domain = /(^|\.)ecomsbd\.com$/.test(host) ? '; Domain=.ecomsbd.com' : '';
  const value = kind === 'CREATOR' ? 'creator' : kind === 'SELLER' ? 'seller' : '';
  return `${KIND_COOKIE}=${value}; Path=/${domain}; Max-Age=${value ? DAYS_30 : 0}; Secure; SameSite=Lax`;
}

export function rememberKindForSite(kind: 'SELLER' | 'CREATOR' | null): void {
  if (typeof document === 'undefined') return;
  document.cookie = kindCookie(kind, window.location.hostname);
}
