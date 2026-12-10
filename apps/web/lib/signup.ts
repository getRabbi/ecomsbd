import { safeNextPath } from './nav.ts';

/**
 * WP-S4: role-based sign-up. `ecomsbd.com` links to `/signup?as=seller|creator`
 * on the workspace origin; that route opens the one sign-in form in sign-up
 * mode with the role picked (and switchable). The role rides three ways so it
 * survives the email or OTP round trip: the query string, this tab's session
 * storage, and Supabase `user_metadata` (read back in whichever browser the
 * confirmation lands). Once a session exists it is stored on the user with
 * `PUT /v1/me/signup-intent`.
 */

export type SignupRole = 'seller' | 'creator';

/** Session-storage key for the picked role (the email-code step reloads nothing, OAuth leaves the page). */
export const SIGNUP_ROLE_KEY = 'ecomsbd.signupAs';

export function signupRole(value: unknown): SignupRole | null {
  if (typeof value !== 'string') return null;
  const role = value.trim().toLowerCase();
  return role === 'seller' || role === 'creator' ? role : null;
}

/** `/signup?as=…&next=…` → the sign-in form in sign-up mode, keeping only safe values. */
export function signupRedirect(search: Record<string, string | string[] | undefined>): string {
  const one = (key: string) => {
    const value = search[key];
    return Array.isArray(value) ? value[0] : value;
  };
  const params = new URLSearchParams({ mode: 'signup' });
  const role = signupRole(one('as'));
  if (role) params.set('as', role);
  const next = safeNextPath(one('next'));
  if (next) params.set('next', next);
  return `/sign-in?${params.toString()}`;
}

/** Where a new account lands when the link named no page: Seller Home or the Studio. */
export function landingFor(role: SignupRole | null): string {
  if (role === 'creator') return '/studio';
  if (role === 'seller') return '/home';
  return '/dashboard';
}
