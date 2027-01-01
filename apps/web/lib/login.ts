/**
 * The rules of the login pages, without a screen (D16 to D28). Supabase decides who gets in;
 * this file decides what a person is told. Self-contained, so `npm test` can load it.
 */

/** Three answers to the address box: good, missing or not an address. */
export function emailOk(value: string): boolean {
  return /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(value.trim());
}

/** D22: the slips we see most. Fixed and short; it only ever asks. */
const SLIPS: Record<string, string> = {
  'gmial.com': 'gmail.com',
  'gmai.com': 'gmail.com',
  'gmil.com': 'gmail.com',
  'gamil.com': 'gmail.com',
  'gnail.com': 'gmail.com',
  'gmail.co': 'gmail.com',
  'gmail.con': 'gmail.com',
  'yaho.com': 'yahoo.com',
  'yahoo.con': 'yahoo.com',
  'hotmial.com': 'hotmail.com',
  'outlok.com': 'outlook.com',
};

/** The address somebody probably meant, or null. */
export function meantEmail(value: string): string | null {
  const at = value.trim().lastIndexOf('@');
  if (at < 1) return null;
  const host = SLIPS[value.trim().slice(at + 1).toLowerCase()];
  return host ? `${value.trim().slice(0, at)}@${host}` : null;
}

export const isGmail = (value: string): boolean => /@gmail\.com$/i.test(value.trim());

/** D23: Supabase asks for 8; the page counts down. */
export const PASSWORD_MIN = 8;
export const passwordLeft = (value: string): number => Math.max(0, PASSWORD_MIN - value.length);

/** What Supabase's error means to the person in front of the page. */
export type Refusal =
  | { kind: 'mismatch' }
  | { kind: 'unconfirmed' }
  | { kind: 'weak' }
  | { kind: 'badEmail' }
  | { kind: 'offline' }
  /** Too many tries from this device: try again after `seconds`. */
  | { kind: 'wait'; seconds: number }
  /** This address, or the project, had enough e-mails for now. */
  | { kind: 'mailWait' }
  | { kind: 'other' };

export interface AuthErrorLike {
  name?: string;
  code?: string;
  status?: number;
  message?: string;
}

const WAIT_SECONDS = 60;

export function refusal(error: AuthErrorLike): Refusal {
  const { code, status } = error;
  if (code === 'over_email_send_rate_limit') return { kind: 'mailWait' };
  if (code === 'over_request_rate_limit' || status === 429) {
    const said = Number(/after (\d+) second/i.exec(error.message ?? '')?.[1]);
    return { kind: 'wait', seconds: said > 0 && said <= 3600 ? said : WAIT_SECONDS };
  }
  if (code === 'email_not_confirmed') return { kind: 'unconfirmed' };
  if (code === 'weak_password') return { kind: 'weak' };
  if (code === 'email_address_invalid' || code === 'validation_failed') return { kind: 'badEmail' };
  if (code === 'invalid_credentials' || status === 400) return { kind: 'mismatch' };
  // supabase-js reports a request that got no answer as status 0.
  if (!status && (error.name === 'AuthRetryableFetchError' || /fetch/i.test(error.message ?? ''))) return { kind: 'offline' };
  return { kind: 'other' };
}

/**
 * The three forms that take an address (sign-up, code, reset) say the same whether or not it
 * has an account: only what has nothing to do with the address is told. Supabase refuses a code
 * for an unknown address, and a second e-mail within a minute for a known one; both would give
 * it away, so both read as sent.
 */
export function aboutAddress(error: AuthErrorLike | null): 'sent' | Refusal {
  if (!error) return 'sent';
  const why = refusal(error);
  return why.kind === 'offline' || why.kind === 'wait' || why.kind === 'badEmail' ? why : 'sent';
}

/** The same for sign-up, where the password is checked before the address is looked up. */
export function aboutSignUp(error: AuthErrorLike | null): 'sent' | Refusal {
  if (!error) return 'sent';
  const why = refusal(error);
  if (why.kind === 'weak' || why.kind === 'other') return error.code === 'user_already_exists' || error.code === 'email_exists' ? 'sent' : why;
  return aboutAddress(error);
}

/** Runs one piece of work at a time: a second click while one is on its way sends nothing. */
export function oneAtATime(onBusy: (busy: boolean) => void): (work: () => Promise<void>) => Promise<void> {
  let running = false;
  return async (work) => {
    if (running) return;
    running = true;
    onBusy(true);
    try {
      await work();
    } finally {
      running = false;
      onBusy(false);
    }
  };
}

/** The step stands in the address (`?mode=`), so the back button goes one step back. */
export type Step = 'login' | 'signup' | 'reset' | 'verify';

export function stepIn(search: string): Step {
  const mode = new URLSearchParams(search).get('mode');
  return mode === 'signup' || mode === 'reset' || mode === 'verify' ? mode : 'login';
}

/** The address of another step: who is joining and where to go stay, old messages go. */
export function toStep(search: string, step: Step): string {
  const next = new URLSearchParams(search);
  if (step === 'login') next.delete('mode');
  else next.set('mode', step);
  for (const key of ['expired', 'error', 'error_code', 'error_description']) next.delete(key);
  const query = next.toString();
  return query ? `?${query}` : '';
}

/** 45 as `0:45`. */
export function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

/** D18: from the third wrong try on, the other ways come first. */
export const TRIES_BEFORE_HELP = 3;

// ------------------------------------------------------ inside another app ---

export interface InApp {
  app: 'Facebook' | 'Messenger' | 'Instagram';
  android: boolean;
}

/** D19: Google refuses its login inside these apps; the browser's name says so. */
export function inAppBrowser(userAgent: string): InApp | null {
  const android = /Android/i.test(userAgent);
  if (/Instagram/i.test(userAgent)) return { app: 'Instagram', android };
  if (/MessengerForiOS|MessengerLite|Orca-Android|com\.facebook\.orca/i.test(userAgent)) return { app: 'Messenger', android };
  if (/FBAN|FBAV|FB_IAB|FBIOS/.test(userAgent)) return { app: 'Facebook', android };
  return null;
}

/** The same page in Chrome on Android; without Chrome the phone's own browser takes it. */
export function chromeIntent(address: string): string {
  const url = new URL(address);
  return `intent://${url.host}${url.pathname}${url.search}#Intent;scheme=https;package=com.android.chrome;S.browser_fallback_url=${encodeURIComponent(address)};end`;
}

/** This page's address for another browser: where to go, who is joining, which language. */
export function carryAddress(here: string, carry: { role: string | null; lang: string }): string {
  const url = new URL(here);
  for (const key of ['error', 'error_code', 'error_description', 'code', 'expired']) url.searchParams.delete(key);
  if (carry.role) url.searchParams.set('as', carry.role);
  url.searchParams.set('lang', carry.lang);
  url.hash = '';
  return url.toString();
}

// -------------------------------------------------------- the way last used ---

export const LOGIN_WAYS = ['google', 'apple', 'password', 'code'] as const;
export type LoginWay = (typeof LOGIN_WAYS)[number];

export function loginWay(value: unknown): LoginWay | null {
  return LOGIN_WAYS.find((way) => way === value) ?? null;
}
