'use client';
import { useEffect, useSyncExternalStore } from 'react';

export type GlassTier = 'full' | 'lite';
type Kit = typeof import('./kit-entry');

let kit: Kit | null = null;
let pending: Promise<Kit> | null = null;
let started = false;
const listeners = new Set<() => void>();

function capable(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    if (localStorage.getItem('glass:lite') === '1') return false;
  } catch {}
  if (matchMedia('(prefers-reduced-transparency: reduce)').matches) return false;
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return false;
  if ((nav.deviceMemory ?? 8) < 6 || (nav.hardwareConcurrency ?? 8) < 6) return false;
  return !!document.createElement('canvas').getContext('webgl2');
}

function load() {
  if (!pending) {
    pending = import('./kit-entry').then((m) => {
      kit = m;
      listeners.forEach((l) => l());
      return m;
    });
  }
  return pending;
}

/** Decide once per page load, after first paint: capable devices fetch the kit when the browser is idle. */
function start() {
  if (started || kit) return;
  started = true;
  if (!capable()) return;
  const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(() => void load(), { timeout: 3000 });
  else setTimeout(() => void load(), 1500);
}

/** The kit once it has loaded (after first paint, when the browser is idle), or null: render the lite look. */
export function useKit(): Kit | null {
  const current = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => kit,
    () => null,
  );
  useEffect(start, []);
  return current;
}
