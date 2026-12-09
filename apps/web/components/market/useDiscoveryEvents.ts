'use client';

import { useCallback, useEffect, useRef } from 'react';

import { api } from '@/lib/api';
import {
  DEAL_EVENTS,
  EventBatch,
  eventId,
  FLUSH_MS,
  ImpressionLedger,
  VISIBLE_MS,
  VISIBLE_RATIO,
  type ClientEvent,
  type EventSink,
  type FeedPosition,
} from '@/lib/discovery';

interface Watched {
  listingId: string;
  where: FeedPosition;
  timer: ReturnType<typeof setTimeout> | null;
}

/**
 * Discovery signals from the browser (V5 §4.3): impressions (≥ 50% visible
 * for ≥ 1 s, once per feed response), opens, shares and searches, batched to
 * `POST /v1/discovery/events` every 15 s, at 20 events, when the page is
 * hidden and when the feed unmounts. Counters only: a failed send is dropped,
 * never retried into the user's way. A V6 list passes its own `sink` (a module
 * constant of `lib/hire-signals.ts`).
 */
export function useDiscoveryEvents(sink: EventSink = DEAL_EVENTS) {
  const { path, subject } = sink;
  const batch = useRef(new EventBatch());
  const ledger = useRef(new ImpressionLedger());
  const watched = useRef(new Map<Element, Watched>());
  const observer = useRef<IntersectionObserver | null>(null);
  const callbacks = useRef(new Map<string, (element: Element | null) => (() => void) | undefined>());

  const send = useCallback((events: ClientEvent[]) => {
    if (events.length === 0) return;
    void api.post(path, { events }).catch(() => undefined);
  }, [path]);

  const track = useCallback(
    (event: Omit<ClientEvent, 'id' | 'platform'>) => {
      const full = batch.current.add({ ...event, id: eventId(), platform: 'web' });
      if (full) send(full);
    },
    [send],
  );

  const flush = useCallback(() => send(batch.current.drain()), [send]);

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined;
    const entries = watched.current;
    observer.current = new IntersectionObserver(
      (changes) => {
        for (const change of changes) {
          const entry = entries.get(change.target);
          if (!entry) continue;
          if (change.intersectionRatio >= VISIBLE_RATIO) {
            entry.timer ??= setTimeout(() => {
              entry.timer = null;
              if (ledger.current.seen(entry.where.request_id, entry.listingId)) {
                track({ type: 'impression', [subject]: entry.listingId, ...entry.where });
              }
            }, VISIBLE_MS);
          } else if (entry.timer) {
            clearTimeout(entry.timer);
            entry.timer = null;
          }
        }
      },
      { threshold: [0, VISIBLE_RATIO] },
    );
    // Cards attached before this effect ran (refs attach first) start now.
    for (const element of entries.keys()) observer.current.observe(element);
    const interval = setInterval(flush, FLUSH_MS);
    const hidden = () => {
      if (document.visibilityState === 'hidden') flush();
    };
    document.addEventListener('visibilitychange', hidden);
    window.addEventListener('pagehide', flush);
    return () => {
      observer.current?.disconnect();
      observer.current = null;
      // Cards keep their entries (their own ref cleanup removes them): a
      // remount (StrictMode) observes them again above.
      for (const entry of entries.values()) {
        if (entry.timer) clearTimeout(entry.timer);
        entry.timer = null;
      }
      clearInterval(interval);
      document.removeEventListener('visibilitychange', hidden);
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, [flush, subject, track]);

  /**
   * A ref callback for one card: `ref={watch(item.id, where)}`. The same
   * callback is returned for the same card of the same response, so a
   * re-render does not restart its one-second clock.
   */
  const watch = useCallback((listingId: string, where: FeedPosition) => {
    const key = `${where.request_id}:${listingId}:${where.position}`;
    let callback = callbacks.current.get(key);
    if (!callback) {
      callback = (element: Element | null) => {
        if (!element) return undefined;
        watched.current.set(element, { listingId, where, timer: null });
        observer.current?.observe(element);
        return () => {
          const entry = watched.current.get(element);
          if (entry?.timer) clearTimeout(entry.timer);
          watched.current.delete(element);
          observer.current?.unobserve(element);
        };
      };
      callbacks.current.set(key, callback);
    }
    return callback;
  }, []);

  return { watch, track, flush };
}
