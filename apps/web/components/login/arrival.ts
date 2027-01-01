'use client';

import { useSyncExternalStore } from 'react';

import { config } from '@/lib/config';
import { loginWay, stepIn, toStep, type LoginWay, type Step } from '@/lib/login';
import { safeNextPath } from '@/lib/nav';
import { readPref, writePref } from '@/lib/prefs';
import { cleanCode, isCode } from '@/lib/referral';
import { SIGNUP_ROLE_KEY, signupRole, type SignupRole } from '@/lib/signup';

/**
 * How somebody came to the login page and where they go next: the address, this tab's session
 * storage, and what this browser remembers. Nothing here is sent anywhere, except the site's
 * own count of started sign-ups.
 */

const query = () => new URLSearchParams(window.location.search);

// ------------------------------------------------------------------- steps ---

const STEP_EVENT = 'ecomsbd:login-step';
let moved = false;
/** Whether somebody went from one step to another since the page was opened. */
export const hasMoved = (): boolean => moved;

export const readStep = (): Step => stepIn(window.location.search);

export function goTo(step: Step): void {
  window.history.pushState(null, '', `${window.location.pathname}${toStep(window.location.search, step)}`);
  moved = true;
  window.dispatchEvent(new Event(STEP_EVENT));
}

function subscribe(onChange: () => void): () => void {
  const back = () => {
    moved = true;
    onChange();
  };
  window.addEventListener('popstate', back);
  window.addEventListener(STEP_EVENT, onChange);
  return () => {
    window.removeEventListener('popstate', back);
    window.removeEventListener(STEP_EVENT, onChange);
  };
}

/** Something read from the address; the page is drawn without it first. */
export function useAddress<T extends string | boolean | null>(read: () => T, before: T): T {
  return useSyncExternalStore(subscribe, read, () => before);
}

/**
 * Supabase sends the browser back with `error` in the query (or the hash) when a Google or
 * Apple round trip does not finish: refused, closed, or a provider error.
 */
export function cameWithError(): boolean {
  return query().has('error') || new URLSearchParams(window.location.hash.slice(1)).has('error');
}

export const cameExpired = (): boolean => query().get('expired') === '1';

// -------------------------------------------------------------------- role ---

/** `/signup?as=…` opens the form with the role picked. */
export const queryRole = (): SignupRole | null => signupRole(new URLSearchParams(window.location.search).get('as'));

/** The role picked in this tab: the address, else what was stashed before Google or Apple. */
export function readRole(): SignupRole | null {
  try {
    return signupRole(window.sessionStorage.getItem(SIGNUP_ROLE_KEY)) ?? queryRole();
  } catch {
    return queryRole();
  }
}

export function stashRole(role: SignupRole | null): void {
  try {
    if (role) window.sessionStorage.setItem(SIGNUP_ROLE_KEY, role);
    else window.sessionStorage.removeItem(SIGNUP_ROLE_KEY);
  } catch {
    // Supabase `user_metadata` still carries the role.
  }
}

/** The site funnel's `signup_started` (first-party, no cookie; failures are silent). */
export function beaconSignupStarted(role: SignupRole, locale: string): void {
  try {
    const body = JSON.stringify({ name: 'signup_started', role, page: 'signup', locale });
    navigator.sendBeacon?.(`${config.apiBaseUrl}/public/site-events`, new Blob([body], { type: 'text/plain' }));
  } catch {
    // Counting is never worth an error.
  }
}

// -------------------------------------------------------------------- next ---

/**
 * Where to go after a Google or Apple round trip. The address handed to Supabase stays exactly
 * `/sign-in`, the allow-listed one, so the destination rides in this tab's session storage.
 */
const NEXT_KEY = 'ecomsbd.signInNext';

export const queryNext = (): string | null => safeNextPath(new URLSearchParams(window.location.search).get('next'));

export function readNext(): string | null {
  const given = queryNext();
  if (given) return given;
  try {
    return safeNextPath(window.sessionStorage.getItem(NEXT_KEY));
  } catch {
    return null;
  }
}

export function stashNext(): void {
  try {
    const next = queryNext();
    if (next) window.sessionStorage.setItem(NEXT_KEY, next);
    else window.sessionStorage.removeItem(NEXT_KEY);
  } catch {
    // Without storage the person lands on their own first page, which is still right.
  }
}

export function clearNext(): void {
  try {
    window.sessionStorage.removeItem(NEXT_KEY);
  } catch {
    // Nothing stored.
  }
}

// ---------------------------------------------------------- the last way in ---

/** D20: the way that worked last time, on this device only. */
const WAY_KEY = 'ecomsbd.loginWay';
const TRY_KEY = 'ecomsbd.loginTry';

export const lastWay = (): LoginWay | null => loginWay(readPref(WAY_KEY));

/** The way being tried now; it counts only once somebody is in. */
export function tryWay(way: LoginWay): void {
  try {
    window.sessionStorage.setItem(TRY_KEY, way);
  } catch {
    // Nothing is marked next time.
  }
}

export function triedWay(): LoginWay | null {
  try {
    return loginWay(window.sessionStorage.getItem(TRY_KEY));
  } catch {
    return null;
  }
}

export function keepWay(): void {
  const way = triedWay();
  if (!way) return;
  writePref(WAY_KEY, way);
  window.sessionStorage.removeItem(TRY_KEY);
}

// ------------------------------------------------------------- shop invites ---

/** A shop's code from its invite link (`/signup?as=seller&ref=…`), used when the shop opens. */
const SHOP_CODE_KEY = 'ecomsbd.shopCode';

/** The code in the address; a creator's invite (`@name`) goes another way, in `next`. */
export function queryShopCode(): string | null {
  const given = query().get('ref');
  return given && !given.includes('@') && isCode(given) ? cleanCode(given) : null;
}

export const keepShopCode = (code: string): void => writePref(SHOP_CODE_KEY, code);
export const keptShopCode = (): string | null => readPref(SHOP_CODE_KEY);

export function forgetShopCode(): void {
  writePref(SHOP_CODE_KEY, null);
}
