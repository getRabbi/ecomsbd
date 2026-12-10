'use client';

import { useEffect, useSyncExternalStore } from 'react';

import { creatorSignupHref, parseSiteConfig, type Availability, type PlanCode, type SiteConfig } from '@/lib/site-config';
import { liveStatus, percentText } from '@/lib/site-live';

import s from './site.module.css';

/**
 * WP "Static public site": the parts of a prerendered page that follow the
 * live site config. The HTML carries the conservative state (`lib/site-static.ts`);
 * once `/v1/public/site-config` answers, these re-render with it. Every
 * variant a part can show is laid out and only one is visible, so an update
 * moves nothing (CLS 0). Without an answer the page keeps what it says.
 */

const SITE_CONFIG_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? ''}/public/site-config`;

let live: SiteConfig | null = null;
let started = false;
const listeners = new Set<() => void>();

function start() {
  if (started || typeof window === 'undefined') return;
  started = true;
  fetch(SITE_CONFIG_URL, { credentials: 'omit', headers: { accept: 'application/json' } })
    .then((response) => (response.ok ? response.json() : null))
    .then((body: unknown) => {
      if (!body) return;
      live = parseSiteConfig(body);
      for (const listener of listeners) listener();
    })
    .catch(() => undefined);
}

// Asked for as soon as this chunk loads, before hydration finishes.
start();

function subscribe(listener: () => void) {
  listeners.add(listener);
  start();
  return () => {
    listeners.delete(listener);
  };
}

/** The live config, or null until it answered (and during hydration). */
export function useLiveConfig(): SiteConfig | null {
  return useSyncExternalStore(
    subscribe,
    () => live,
    () => null,
  );
}

const STATES: readonly Availability[] = ['LIVE', 'EARLY_ACCESS', 'COMING_SOON'];

/** `StatusBadge` on the static site: the three labels laid out, the live one shown. */
export function LiveBadge({
  feature,
  initial,
  labels,
  classes,
  base,
}: {
  feature: string;
  initial: Availability;
  labels: Record<Availability, string>;
  classes: Record<Availability, string | undefined>;
  base: string;
}) {
  const config = useLiveConfig();
  const value = config ? liveStatus(config, feature, initial) : initial;
  return (
    <span className={`${base} ${classes[value]}`} data-status={value} data-feature={feature}>
      <span className={s.swap}>
        {STATES.map((state) => (
          <span key={state} className={state === 'LIVE' ? s.swapDot : undefined} data-off={state === value ? undefined : ''}>
            {labels[state]}
          </span>
        ))}
      </span>
    </span>
  );
}

/** The creator button's words: "Join" only while creator sign-up is open to everyone. */
export function LiveCreatorCta({ open, closed }: { open: string; closed: string }) {
  const config = useLiveConfig();
  const isOpen = config?.market.creator_signup === 'OPEN';
  return (
    <span className={s.swap}>
      <span data-off={isOpen ? undefined : ''}>{open}</span>
      <span data-off={isOpen ? '' : undefined}>{closed}</span>
    </span>
  );
}

/** A fee from the fee table, in the page's language. */
export function LiveFee({
  table,
  plan,
  initial,
  locale,
}: {
  table: 'market_seller_bps' | 'hire_seller_bps';
  plan: PlanCode;
  initial: string;
  locale: 'en' | 'bn';
}) {
  const fees = useLiveConfig()?.fees;
  return <>{fees ? percentText(fees[table][plan], locale) : initial}</>;
}

/**
 * `/earn?ref=<handle>`: a creator's invite travels through sign-up to the
 * Studio (WP-M6.3). The server read it per request; the static page reads it
 * here and points the page's own creator buttons (hero and final) at it.
 */
export function EarnRef() {
  useEffect(() => {
    const ref = new URLSearchParams(window.location.search).get('ref');
    if (!ref) return;
    const href = creatorSignupHref(ref);
    for (const link of document.querySelectorAll<HTMLAnchorElement>(
      'a[data-cta="creator"][data-cta-pos="hero"], a[data-cta="creator"][data-cta-pos="final"]',
    )) {
      link.setAttribute('href', href);
    }
  }, []);
  return null;
}
