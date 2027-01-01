'use client';

import { refusal } from '@/lib/login';
import { getSupabase } from '@/lib/supabase';

import { stashNext, tryWay } from './arrival';

/**
 * Off to Google or Apple. PKCE: the browser client keeps the verifier, Supabase sends the
 * browser back here with `?code=`, and the client exchanges it as the page loads. Returns only
 * when the browser did not leave.
 */
export async function leaveFor(provider: 'google' | 'apple'): Promise<'offline' | 'stopped' | null> {
  stashNext();
  tryWay(provider);
  const { error } = await getSupabase().auth.signInWithOAuth({
    provider,
    options: { redirectTo: `${window.location.origin}/sign-in` },
  });
  if (!error) return null;
  return refusal(error).kind === 'offline' ? 'offline' : 'stopped';
}
