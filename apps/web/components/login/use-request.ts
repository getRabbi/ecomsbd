'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { useLoaderWhile } from '@/components/Loader';
import { oneAtATime } from '@/lib/login';

/** One request at a time: a second click while one is on its way sends nothing. */
export function useRequest(): { busy: boolean; run: (work: () => Promise<void>) => Promise<void> } {
  const [busy, setBusy] = useState(false);
  useLoaderWhile(busy);
  const [run] = useState(() => oneAtATime(setBusy));
  return { busy, run };
}

/** Seconds left until a moment; it stays right when the phone slept in between. */
export function useCountdown(first = 0): [number, (seconds: number) => void] {
  const [until, setUntil] = useState(() => Date.now() + first * 1000);
  const [left, setLeft] = useState(first);
  const start = useCallback((seconds: number) => {
    setUntil(Date.now() + seconds * 1000);
    setLeft(seconds);
  }, []);
  useEffect(() => {
    if (left <= 0) return;
    const timer = window.setTimeout(() => setLeft(Math.max(0, Math.ceil((until - Date.now()) / 1000))), 1000);
    return () => window.clearTimeout(timer);
  }, [left, until]);
  return [left, start];
}

/** "We try again when it is back": runs the last try once, when the internet returns. */
export function useWhenOnline(waiting: boolean, again: () => void): void {
  const latest = useRef(again);
  useEffect(() => {
    latest.current = again;
  });
  useEffect(() => {
    if (!waiting) return;
    const back = () => latest.current();
    window.addEventListener('online', back, { once: true });
    return () => window.removeEventListener('online', back);
  }, [waiting]);
}
