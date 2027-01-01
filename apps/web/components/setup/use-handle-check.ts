'use client';

import { useEffect, useState } from 'react';

import { api } from '@/lib/api';
import { handleShaped, type HandleState } from '@/lib/setup';

const PAUSE_MS = 400;

export type HandleCheck = HandleState | 'checking' | 'unknown';

/** Asks the API whether a name is free once somebody stops typing; `null` while there is none. */
export function useHandleCheck(handle: string, on: boolean): HandleCheck | null {
  const [answer, setAnswer] = useState<{ handle: string; state: HandleCheck } | null>(null);
  const ask = on && handleShaped(handle);
  useEffect(() => {
    if (!ask) return;
    let current = true;
    const timer = window.setTimeout(async () => {
      let state: HandleCheck = 'unknown';
      try {
        state = (await api.get<{ state: HandleState }>('/creators/handle', { name: handle })).state;
      } catch {
        // No answer, or an API from before this read: saving checks the name anyway.
      }
      if (current) setAnswer({ handle, state });
    }, PAUSE_MS);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [ask, handle]);
  if (!on || !handle) return null;
  if (!ask) return 'format';
  return answer?.handle === handle ? answer.state : 'checking';
}
