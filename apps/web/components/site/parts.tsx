import type { ReactNode } from 'react';

import { courierName } from '@/lib/couriers';
import { requestAccessHref, siteCouriers, type Availability, type FeatureKey, type SiteConfig } from '@/lib/site-config';
import { listOr, siteCopy, type SiteLocale } from '@/lib/site-copy';
import { payoutText } from '@/lib/site-live';
import { STATIC_SITE } from '@/lib/site-static';
import { keepLastWords } from '@/lib/site-text';

import { Glyph } from './glyphs';
import { LivePayout } from './live';
import s from './site.module.css';

/**
 * WP-S1b/S2: small pieces every public page shares — "Request access", the
 * courier list for copy, section heads and the inner pages' head.
 */

/** `free` while creators withdraw without a fee, else `fee` with the rate (`{payout}`). */
export function Payout({ config, ...words }: { free: string; fee: string; config: SiteConfig; locale: SiteLocale; values?: Record<string, string> }) {
  const all = { ...words, bps: config.pricing?.payout_fee_bps ?? 0 };
  return STATIC_SITE ? <LivePayout {...all} /> : <>{payoutText(all)}</>;
}

export interface FaqItem {
  q: string;
  a: string;
  /** The answer as it follows the withdrawal fee; `a` is what it says now. */
  live?: ReactNode;
}

export function payoutAnswer(q: string, free: string, fee: string, config: SiteConfig, locale: SiteLocale): FaqItem {
  return {
    q,
    a: payoutText({ free, fee, locale, bps: config.pricing?.payout_fee_bps ?? 0 }),
    live: <Payout free={free} fee={fee} config={config} locale={locale} />,
  };
}

/** "Request access" next to an EARLY_ACCESS feature; nothing otherwise. */
export function RequestAccess({
  value,
  feature,
  locale,
}: {
  value: Availability;
  feature: FeatureKey;
  locale: SiteLocale;
}) {
  if (value !== 'EARLY_ACCESS') return null;
  return (
    <a className={s.requestLink} href={requestAccessHref(feature)}>
      {siteCopy[locale].common.requestAccess}
      <Glyph name="arrow" size={16} className={s.arrow} />
    </a>
  );
}

/** Courier names for copy, joined with "or"; "your courier" when none is known. */
export function courierList(config: SiteConfig, locale: SiteLocale): string {
  const names = siteCouriers(config).map((c) => courierName(c));
  return names.length ? listOr(names, locale) : siteCopy[locale].nav.yourCourier;
}

export function SectionHead({
  eyebrow,
  title,
  lead,
  id,
  extra,
  center = false,
}: {
  eyebrow?: string;
  title: string;
  lead?: string;
  id: string;
  extra?: ReactNode;
  center?: boolean;
}) {
  return (
    <div className={`${s.head} ${center ? s.headCenter : ''}`}>
      {eyebrow ? <p className={s.eyebrow}>{eyebrow}</p> : null}
      <h2 className={s.h2} id={id}>
        {keepLastWords(title)}
      </h2>
      {lead ? <p className={s.lead}>{keepLastWords(lead)}</p> : null}
      {extra}
    </div>
  );
}

/** The top of an inner page: eyebrow, the page's one h1, a lead and optional actions. */
export function PageHead({
  eyebrow,
  title,
  lead,
  children,
}: {
  eyebrow: string;
  title: string;
  lead: string;
  children?: ReactNode;
}) {
  return (
    <section className={s.pageHead} aria-labelledby="page-title">
      <div className={s.wrap}>
        <p className={s.eyebrow}>{eyebrow}</p>
        <h1 className={s.pageTitle} id="page-title">
          {keepLastWords(title)}
        </h1>
        <p className={s.pageLead}>{keepLastWords(lead)}</p>
        {children ? <div className={s.pageCtas}>{children}</div> : null}
      </div>
    </section>
  );
}
