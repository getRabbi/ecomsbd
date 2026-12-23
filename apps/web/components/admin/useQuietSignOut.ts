import { useEffect } from 'react';

const QUIET_MS = 30 * 60_000;

/**
 * Signs out after half an hour without a click or a key in any tab of the panel. The tabs tell
 * each other, because the login they share ends for all of them. The clock is read, not
 * counted, so a computer that slept through it signs out when it wakes.
 */
export function useQuietSignOut(on: boolean, signOut: () => void) {
  useEffect(() => {
    if (!on) return undefined;
    let last = Date.now();
    let told = last;
    const tabs = new BroadcastChannel('ecomsbd-panel');
    tabs.onmessage = () => {
      last = Date.now();
    };
    const check = () => {
      if (Date.now() - last >= QUIET_MS) signOut();
    };
    const busy = () => {
      // First, or the click that wakes a sleeping computer would count as work.
      check();
      last = Date.now();
      if (last - told > 60_000) {
        told = last;
        tabs.postMessage('busy');
      }
    };
    const events = ['pointerdown', 'keydown'] as const;
    for (const name of events) window.addEventListener(name, busy, { capture: true, passive: true });
    const timer = window.setInterval(check, 30_000);
    return () => {
      for (const name of events) window.removeEventListener(name, busy, { capture: true });
      window.clearInterval(timer);
      tabs.close();
    };
  }, [on, signOut]);
}
