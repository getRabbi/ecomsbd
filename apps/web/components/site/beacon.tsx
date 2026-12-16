'use client';

import { useEffect } from 'react';

import { config } from '@/lib/config';
import { ctaPosition, type CtaPosition, type SitePageCode } from '@/lib/site-config';
import type { SiteLocale } from '@/lib/site-copy';

/**
 * WP-S7: the public site's first-party funnel beacon. One `landing_view` per
 * page view and a `cta_click` for every role button (`data-cta="seller"` or
 * `"creator"`), with where it sits (`data-cta-pos`, WP-S2). No cookie, no storage, no visitor id: the API counts a visit
 * once per address, page and day from a keyed hash it never stores. Sent as
 * `text/plain` so `sendBeacon` needs no CORS preflight; a failure is silent.
 */

type SiteEvent = {
  name: 'landing_view' | 'cta_click';
  page: SitePageCode;
  locale: SiteLocale;
  role?: 'seller' | 'creator';
  position?: CtaPosition;
};

function send(event: SiteEvent) {
  try {
    const url = `${config.apiBaseUrl}/public/site-events`;
    const body = JSON.stringify(event);
    if (navigator.sendBeacon?.(url, new Blob([body], { type: 'text/plain' }))) return;
    void fetch(url, { method: 'POST', body, keepalive: true, mode: 'no-cors' }).catch(() => undefined);
  } catch {
    // Counting is never worth an error on the page.
  }
}

export function SiteBeacon({ page, locale }: { page: SitePageCode | null; locale: SiteLocale }) {
  // P2 #7: the document's language follows the page after a client-side language switch
  // (the static build already writes it into each Bangla file).
  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);
  useEffect(() => {
    if (!page) return;
    send({ name: 'landing_view', page, locale });
    const onClick = (event: MouseEvent) => {
      const target = event.target instanceof Element ? event.target.closest('[data-cta]') : null;
      const role = target?.getAttribute('data-cta');
      if (role !== 'seller' && role !== 'creator') return;
      const position = ctaPosition(target?.getAttribute('data-cta-pos'));
      send({ name: 'cta_click', page, locale, role, ...(position ? { position } : {}) });
    };
    document.addEventListener('click', onClick, { capture: true });
    return () => document.removeEventListener('click', onClick, { capture: true });
  }, [page, locale]);
  return null;
}
