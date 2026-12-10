import Link from 'next/link';
import type { ReactNode } from 'react';

import { courierName } from '@/lib/couriers';
import { money, number, percent } from '@/lib/network';
import {
  paidWorkLive,
  requestAccessHref,
  siteCouriers,
  workModes,
  type Availability,
  type FeatureKey,
  type PlanCode,
  type SiteConfig,
} from '@/lib/site-config';
import { fillCopy, listOr, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import s from './site.module.css';

/**
 * WP-S1b: the pieces every public page shares — the three status chips,
 * "Request access", section heads, the fee table and the FAQ list — so a
 * feature reads the same on the home, /fees, /sell, /earn and /how-it-works.
 */

export function Status({ value, locale }: { value: Availability; locale: SiteLocale }) {
  const t = siteCopy[locale].common;
  if (value === 'LIVE') return <span className={`${s.chip} ${s.chipLive}`}>{t.live}</span>;
  if (value === 'EARLY_ACCESS') return <span className={`${s.chip} ${s.chipEarly}`}>{t.early}</span>;
  return <span className={`${s.chip} ${s.chipSoon}`}>{t.soon}</span>;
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
}: {
  eyebrow: string;
  title: string;
  lead?: string;
  id: string;
  extra?: ReactNode;
}) {
  return (
    <div className={s.head}>
      <p className={s.eyebrow}>{eyebrow}</p>
      <h2 className={s.h2} id={id}>
        {title}
      </h2>
      {lead ? <p className={s.lead}>{lead}</p> : null}
      {extra}
    </div>
  );
}

// ----------------------------------------------------------------- fees ---


function limit(value: number, locale: SiteLocale): string {
  if (value < 0) return siteCopy[locale].fees.unlimited;
  return number(value, locale);
}

export function Fees({
  locale,
  config,
  allLink = true,
  headingLevel = 2,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  allLink?: boolean;
  headingLevel?: 2 | 3;
}) {
  const fees = config.fees;
  const plans = [...config.plans].sort(
    (a, b) => ['free', 'starter', 'pro'].indexOf(a.code) - ['free', 'starter', 'pro'].indexOf(b.code),
  );
  if (!fees || !plans.length) return null;
  const t = siteCopy[locale].fees;
  const modes = workModes(config);
  const dealsEarly = modes.commission !== 'LIVE';
  const hiresEarly = !paidWorkLive(config);
  const earlyNote = dealsEarly && hiresEarly ? t.earlyBoth : dealsEarly ? t.earlyDeals : hiresEarly ? t.earlyHires : null;
  const promoDate = fees.market_promo
    ? new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', {
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      }).format(new Date(`${fees.market_promo.until}T00:00:00+06:00`))
    : null;
  const bps = (table: Record<PlanCode, number>, code: PlanCode) => percent(table[code], locale);
  return (
    <section
      className={`${s.section} ${s.band}`}
      aria-labelledby={headingLevel === 2 ? 'fees-title' : undefined}
      aria-label={headingLevel === 2 ? undefined : t.title}
      id="fees"
    >
      <div className={s.wrap}>
        {headingLevel === 2 ? (
          <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="fees-title" />
        ) : null}
        {config.billing.free_launch ? <p className={s.feeEarly}>{t.freeLaunch}</p> : null}
        {earlyNote ? (
          <p className={s.feeEarly}>
            <Status value="EARLY_ACCESS" locale={locale} />
            {earlyNote}
          </p>
        ) : null}
        <div className={s.plans}>
          {plans.map((plan) => (
            <article className={s.plan} key={plan.code} data-plan={plan.code} aria-labelledby={`plan-${plan.code}`}>
              <h3 className={s.planName} id={`plan-${plan.code}`}>
                {plan.name}
              </h3>
              <p className={s.price}>
                <strong>{plan.monthly_price_paisa === 0 ? t.free : money(plan.monthly_price_paisa, locale)}</strong>
                {plan.monthly_price_paisa === 0 ? null : <span>{t.perMonth}</span>}
              </p>
              <dl className={s.planRows}>
                <div className={s.planRow}>
                  <dt>{t.dealFee}</dt>
                  <dd>{bps(fees.market_seller_bps, plan.code)}</dd>
                  <small>{t.dealFeeNote}</small>
                </div>
                <div className={s.planRow}>
                  <dt>{t.hireFee}</dt>
                  <dd>{bps(fees.hire_seller_bps, plan.code)}</dd>
                  <small>{t.hireFeeNote}</small>
                </div>
                <div className={s.planRow}>
                  <dt>{t.orders}</dt>
                  <dd>{limit(plan.limits.orders_monthly, locale)}</dd>
                </div>
                <div className={s.planRow}>
                  <dt>{t.couriers}</dt>
                  <dd>{limit(plan.limits.courier_accounts, locale)}</dd>
                </div>
                <div className={s.planRow}>
                  <dt>{t.sms}</dt>
                  <dd>{limit(plan.limits.sms_segments_monthly, locale)}</dd>
                </div>
                <div className={s.planRow}>
                  <dt>{t.team}</dt>
                  <dd>{limit(plan.limits.team_members, locale)}</dd>
                </div>
              </dl>
            </article>
          ))}
        </div>
        <ul className={s.feeNotes}>
          {fees.market_seller_bps.starter < fees.market_seller_bps.free ? (
            <li>
              <span className={s.save}>
                {fillCopy(t.save, {
                  from: bps(fees.market_seller_bps, 'free'),
                  to: bps(fees.market_seller_bps, 'starter'),
                })}
              </span>
            </li>
          ) : null}
          {fees.market_promo && promoDate ? (
            <li>{fillCopy(t.promo, { fee: percent(fees.market_promo.bps, locale), until: promoDate })}</li>
          ) : null}
          <li>
            {t.creators}{' '}
            {fillCopy(t.creatorsHire, { fee: percent(fees.hire_creator_bps, locale) })}
          </li>
          {allLink ? (
            <li>
              <Link prefetch={false} className={s.textLink} href={sitePath('/fees', locale)}>
                {t.all}
                <Glyph name="arrow" size={18} className={s.arrow} />
              </Link>
            </li>
          ) : null}
        </ul>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ faq ---

/** Questions and answers, with the same text as FAQPage structured data. */
export function FaqSection({
  locale,
  items,
  eyebrow,
  title,
  id = 'faq',
  band = false,
}: {
  locale: SiteLocale;
  items: { q: string; a: string }[];
  eyebrow: string;
  title: string;
  id?: string;
  band?: boolean;
}) {
  return (
    <section className={`${s.section} ${band ? s.band : ''}`} aria-labelledby={`${id}-title`} id={id}>
      <div className={`${s.wrap} ${s.faqGrid}`}>
        <div className={s.faqHead}>
          <SectionHead eyebrow={eyebrow} title={title} id={`${id}-title`} />
        </div>
        <div className={s.faqList}>
          {items.map((item) => (
            <details className={s.faqItem} key={item.q}>
              <summary>
                {item.q}
                <Glyph name="plus" size={22} className={s.plus} />
              </summary>
              <p>{item.a}</p>
            </details>
          ))}
        </div>
      </div>
      <script
        type="application/ld+json"
        // Structured data for search: the same questions and answers as above.
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'FAQPage',
            inLanguage: locale === 'bn' ? 'bn-BD' : 'en',
            mainEntity: items.map((item) => ({
              '@type': 'Question',
              name: item.q,
              acceptedAnswer: { '@type': 'Answer', text: item.a },
            })),
          }).replace(/</g, '\\u003c'),
        }}
      />
    </section>
  );
}


// ------------------------------------------------------------ page head ---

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
          {title}
        </h1>
        <p className={s.pageLead}>{lead}</p>
        {children ? <div className={s.pageCtas}>{children}</div> : null}
      </div>
    </section>
  );
}
