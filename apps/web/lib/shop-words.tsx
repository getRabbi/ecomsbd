'use client';

import { useEffect, useMemo, useState, type ReactNode } from 'react';

import { translate } from './i18n';
import { SessionContext, useSession, type SessionState } from './session';

/**
 * The same session in a shop's own words: where a creator reads "deal" or "hire", a shop reads
 * "product" or "job" (`seller-words.ts`). Seller screens bring the words; other pages fetch them.
 */
export function ShopWords({ on, children }: { on: boolean; children: ReactNode }) {
  const session = useSession();
  const [words, setWords] = useState(false);
  useEffect(() => {
    if (on) void import('./seller-words-register').then(() => setWords(true), () => undefined);
  }, [on]);
  // The words may arrive after the first draw; the page is then written again.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const value = useMemo<SessionState>(() => (on ? { ...session, t: (key, vars) => translate(session.locale, key, vars, true) } : session), [on, session, words]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
