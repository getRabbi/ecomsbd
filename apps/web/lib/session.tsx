'use client';

import type { Session } from '@supabase/supabase-js';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';
import { preconnect } from 'react-dom';

import { config } from './config';
import type { Locale, StringKey, translate } from './i18n';
import { rememberKindForSite } from './kind-cookie';
import { takeLang } from './lang-param';
import { answersBelongTo } from './last-answers';
import { getSupabase, signOutHere } from './supabase';

/**
 * Who is signed in, and which language they read.
 *
 * The session comes from Supabase and nothing else: there is no parallel
 * "current user" fetched from the API and kept in sync, because two sources of
 * truth for *are you signed in* is how a dashboard ends up showing a shop to
 * someone whose session ended.
 */

export interface SessionState {
  session: Session | null;
  /** `true` until Supabase has restored the session from storage. */
  loading: boolean;
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (key: StringKey, vars?: Record<string, string | number>) => string;
  signOut: () => Promise<void>;
  /**
   * `true` after Supabase exchanged a password-reset link in this tab. Only
   * then may the reset screen offer a new password: an ordinary session that
   * happens to open that page has proved nothing about owning the inbox.
   */
  recovery: boolean;
  endRecovery: () => void;
  /**
   * The last session ended because this person pressed Sign out — as opposed
   * to expiring, being revoked, or ending in another tab. Only the latter
   * earns a "your session ended" message and a way back to the same page.
   */
  endedByUser: boolean;
}

export const SessionContext = createContext<SessionState | null>(null);

const LOCALE_KEY = 'ecomsbd.locale';

//: Used when localStorage is unavailable — a private window, or storage
//: blocked. Without it the choice would not even apply for the current visit,
//: because the stored value is the only state there is.
let fallbackLocale: Locale = 'en';

function readStoredLocale(): Locale {
  try {
    const stored = window.localStorage.getItem(LOCALE_KEY);
    if (stored === 'bn' || stored === 'en') {
      return stored;
    }
  } catch {
    // Fall through to the in-memory value.
  }
  return fallbackLocale;
}

/**
 * D8: a link from ecomsbd.com says which language its reader uses (`?lang=bn`). Kept before the
 * first draw, then taken out of the address. Google and Apple come back to an address without
 * it, and the kept choice is what they find.
 */
function keepLinkedLocale(): void {
  if (typeof window === 'undefined') return;
  const { lang, search } = takeLang(window.location.search);
  if (search === window.location.search) return;
  if (lang) {
    fallbackLocale = lang;
    try {
      window.localStorage.setItem(LOCALE_KEY, lang);
    } catch {
      // The in-memory value above holds for this visit.
    }
  }
  window.history.replaceState(window.history.state, '', `${window.location.pathname}${search}${window.location.hash}`);
}
keepLinkedLocale();

//: Dispatched by `setLocale`. `storage` only fires in *other* tabs, so without
//: this the tab that made the change would be the one tab that did not update.
const LOCALE_EVENT = 'ecomsbd:locale';

function subscribeToLocale(onChange: () => void): () => void {
  window.addEventListener('storage', onChange);
  window.addEventListener(LOCALE_EVENT, onChange);
  return () => {
    window.removeEventListener('storage', onChange);
    window.removeEventListener(LOCALE_EVENT, onChange);
  };
}

/** Pages that bring their own words ask `t` for nothing. */
const wordless: typeof translate = (_locale, key) => key;

/**
 * `say` is the app's dictionary (`translate`). The layout of the workspace hands it in;
 * the login pages do not, so nobody loads 200 KB of the app's words to log in.
 */
export function SessionProvider({ children, say = wordless }: { children: ReactNode; say?: typeof translate }) {
  // Sent with the page itself: both connections (~0.6 s to the API) open while the scripts load.
  preconnect(new URL(config.supabaseUrl).origin, { crossOrigin: 'anonymous' });
  preconnect(new URL(config.apiBaseUrl).origin, { crossOrigin: 'anonymous' });

  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [recovery, setRecovery] = useState(false);
  const [endedByUser, setEndedByUser] = useState(false);

  useEffect(() => {
    const supabase = getSupabase();
    let active = true;

    supabase.auth.getSession().then(({ data }) => {
      if (active) {
        answersBelongTo(data.session?.user.id ?? null);
        // Nobody is logged in: the site must not offer "Open my shop" either.
        if (!data.session) rememberKindForSite(null);
        setSession(data.session);
        setLoading(false);
      }
    });

    // Covers a token refresh, a sign-out in another tab, and an expiry while
    // the page sits open overnight — all of which must move the UI, not just
    // start failing requests.
    const { data: subscription } = supabase.auth.onAuthStateChange((event, next) => {
      answersBelongTo(next?.user.id ?? null);
      setSession(next);
      setLoading(false);
      if (event === 'PASSWORD_RECOVERY') {
        setRecovery(true);
      } else if (event === 'SIGNED_IN') {
        setEndedByUser(false);
      } else if (event === 'SIGNED_OUT') {
        rememberKindForSite(null);
        setRecovery(false);
      }
    });

    return () => {
      active = false;
      subscription.subscription.unsubscribe();
    };
  }, []);

  // localStorage *is* the state. Subscribing to it rather than mirroring it
  // into React state means there is one value, not two that can disagree — and
  // a language changed in another tab arrives here, which a read on mount
  // would have missed. The third argument is the server snapshot, since this
  // renders on the server before any storage exists.
  const locale = useSyncExternalStore(
    subscribeToLocale,
    readStoredLocale,
    (): Locale => 'en',
  );

  // The root layout renders `<html lang="en">`; follow the seller's choice so
  // screen readers and the browser's text rules read Bangla as Bangla. Public
  // pages (terms, privacy, the confirm link) still set `lang` on their own
  // wrapper, which wins inside it.
  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    fallbackLocale = next;
    try {
      window.localStorage.setItem(LOCALE_KEY, next);
    } catch {
      // Private mode, or storage disabled. The in-memory value above still
      // applies, so the choice holds for this visit — it is simply not
      // remembered next time.
    }
    window.dispatchEvent(new Event(LOCALE_EVENT));
  }, []);

  const signOut = useCallback(async () => {
    setEndedByUser(true);
    await signOutHere();
    setSession(null);
  }, []);

  const endRecovery = useCallback(() => setRecovery(false), []);

  const value = useMemo<SessionState>(
    () => ({
      session,
      loading,
      locale,
      setLocale,
      t: (key, vars) => say(locale, key, vars),
      signOut,
      recovery,
      endRecovery,
      endedByUser,
    }),
    [session, loading, locale, setLocale, say, signOut, recovery, endRecovery, endedByUser],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionState {
  const value = useContext(SessionContext);
  if (value === null) {
    throw new Error('useSession must be used inside SessionProvider');
  }
  return value;
}

/** Just the translator, for components that need nothing else. */
export function useT() {
  return useSession().t;
}
