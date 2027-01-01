'use client';

import { useEffect, useSyncExternalStore, type ReactNode } from 'react';

import { creatorSignupHref, parseSiteConfig, type Availability, type SiteConfig, type SiteLang } from '@/lib/site-config';
import { liveStatus } from '@/lib/site-live';

import { EpsStrip } from '@/components/fees/EpsStrip';

import f from './frame.module.css';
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

/** The "opening in stages" note keeps its place but not its words once the live config says it is open. */
export function LiveEarly({ children }: { children: ReactNode }) {
  const config = useLiveConfig();
  const open = config !== null && config.status.commission === 'LIVE' && liveStatus(config, 'paid_work', 'EARLY_ACCESS') === 'LIVE';
  return (
    <div className={s.feeNotesTop} style={open ? { visibility: 'hidden' } : undefined}>
      {children}
    </div>
  );
}

/** EPS's "Pay with" strip, the last thing on the page: nothing below it moves when it comes. */
export function LiveEps({ label, initial }: { label: string; initial: boolean }) {
  return (useLiveConfig()?.money.online_payments ?? initial) ? <EpsStrip dark label={label} className={f.footPay} /> : null;
}

/** Words that are true only while shops can pay online. */
export function WhenOnline({ initial, children }: { initial: boolean; children: ReactNode }) {
  return (useLiveConfig()?.money.online_payments ?? initial) ? <span>{children}</span> : null;
}

/** One line for a feature that is open, another until the live config says so. */
export function WhenLive({ feature, live, until }: { feature: string; live: string; until: string }) {
  const config = useLiveConfig();
  return <>{config && liveStatus(config, feature, 'EARLY_ACCESS') === 'LIVE' ? live : until}</>;
}

/** D5: a link to the deals exists only while there is a deal to take. */
export function OpenDeals({ children }: { children: ReactNode }) {
  return useLiveConfig()?.market.open_deals ? <>{children}</> : null;
}

/**
 * `/earn?ref=<handle>`: a creator's invite travels through sign-up to the
 * Studio (WP-M6.3). The server read it per request; the static page reads it
 * here and points the page's own creator buttons (hero and final) at it.
 */
export function EarnRef({ locale }: { locale: SiteLang }) {
  useEffect(() => {
    const ref = new URLSearchParams(window.location.search).get('ref');
    if (!ref) return;
    const href = creatorSignupHref(locale, ref);
    for (const link of document.querySelectorAll<HTMLAnchorElement>(
      'a[data-cta="creator"][data-cta-pos="hero"], a[data-cta="creator"][data-cta-pos="final"]',
    )) {
      link.setAttribute('href', href);
    }
  }, [locale]);
  return null;
}
