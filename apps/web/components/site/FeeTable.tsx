import Link from 'next/link';

import { money, number, percent } from '@/lib/network';
import { paidWorkLive, workModes, type PlanCode, type SiteConfig } from '@/lib/site-config';
import { fillCopy, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';
import { STATIC_SITE } from '@/lib/site-static';

import { Glyph } from './glyphs';
import { LiveFee } from './live';
import { SectionHead } from './parts';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S1b/S2: the three plans from the site config. `short` (the home and
 * `/sell`) shows the price and the two fees with a link to `/fees`; `full`
 * (`/fees`) adds the limits. One early-access note, never a badge per row.
 */

function limit(value: number, locale: SiteLocale): string {
  if (value < 0) return siteCopy[locale].fees.unlimited;
  return number(value, locale);
}

export function FeeTable({
  locale,
  config,
  variant = 'short',
}: {
  locale: SiteLocale;
  config: SiteConfig;
  /** `home` (S4): one launch line, no notes; on phones the whole table folds to one line. */
  variant?: 'short' | 'full' | 'home';
}) {
  const fees = config.fees;
  const plans = [...config.plans].sort(
    (a, b) => ['free', 'starter', 'pro'].indexOf(a.code) - ['free', 'starter', 'pro'].indexOf(b.code),
  );
  if (!fees || !plans.length) return null;
  const t = siteCopy[locale].fees;
  const full = variant === 'full';
  const home = variant === 'home';
  const modes = workModes(config);
  const dealsEarly = modes.commission !== 'LIVE';
  const hiresEarly = !paidWorkLive(config);
  const earlyNote = dealsEarly && hiresEarly ? t.earlyBoth : dealsEarly ? t.earlyDeals : hiresEarly ? t.earlyHires : null;
  const earlyFeature = dealsEarly ? 'commission' : 'paid_work';
  const promoDate = fees.market_promo
    ? new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', {
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      }).format(new Date(`${fees.market_promo.until}T00:00:00+06:00`))
    : null;
  const bps = (table: Record<PlanCode, number>, code: PlanCode) => percent(table[code], locale);
  // The static site: the build's fee until the live config answers.
  const cell = (table: 'market_seller_bps' | 'hire_seller_bps', code: PlanCode) =>
    STATIC_SITE ? (
      <LiveFee table={table} plan={code} initial={bps(fees[table], code)} locale={locale} />
    ) : (
      bps(fees[table], code)
    );
  const cheapest = plans[plans.length - 1]?.code ?? 'free';
  return (
    <section
      className={`${s.section} ${s.toneBand}${home ? ` ${s.feesHome}` : ''}`}
      aria-labelledby={full ? undefined : 'fees-title'}
      aria-label={full ? t.title : undefined}
      id="fees"
    >
      <div className={s.wrap}>
        {home ? (
          <Link prefetch={false} className={s.feesLine} href={sitePath('/fees', locale)}>
            <span>
              <strong>{t.eyebrow}</strong>
              <span>
                {fillCopy(t.oneLine, {
                  from: bps(fees.market_seller_bps, 'free'),
                  to: bps(fees.market_seller_bps, cheapest),
                })}
              </span>
            </span>
            <Glyph name="arrow" size={18} />
          </Link>
        ) : null}
        {full ? null : <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="fees-title" center />}
        {home ? (
          // One launch line: the stages of each feature are in "Coming next".
          config.billing.free_launch || earlyNote ? (
            <div className={s.feeNotesTop}>
              <p className={s.feeNote}>{config.billing.free_launch ? t.freeLaunch : earlyNote}</p>
            </div>
          ) : null
        ) : config.billing.free_launch || earlyNote ? (
          <div className={s.feeNotesTop}>
            {config.billing.free_launch ? <p className={s.feeNote}>{t.freeLaunch}</p> : null}
            {earlyNote ? (
              <p className={s.feeNote}>
                <StatusBadge value="EARLY_ACCESS" locale={locale} feature={earlyFeature} />
                {earlyNote}
              </p>
            ) : null}
          </div>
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
                  <dd>{cell('market_seller_bps', plan.code)}</dd>
                  <dd className={s.planNote}>{t.dealFeeNote}</dd>
                </div>
                <div className={s.planRow}>
                  <dt>{t.hireFee}</dt>
                  <dd>{cell('hire_seller_bps', plan.code)}</dd>
                  <dd className={s.planNote}>{t.hireFeeNote}</dd>
                </div>
                {full ? (
                  <>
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
                  </>
                ) : null}
              </dl>
            </article>
          ))}
        </div>
        {home ? null : (
          <ul className={s.feeNotes}>
            {fees.market_seller_bps.starter < fees.market_seller_bps.free ? (
              <li>
                {fillCopy(t.save, {
                  from: bps(fees.market_seller_bps, 'free'),
                  to: bps(fees.market_seller_bps, 'starter'),
                })}
              </li>
            ) : null}
            {fees.market_promo && promoDate ? (
              <li>{fillCopy(t.promo, { fee: percent(fees.market_promo.bps, locale), until: promoDate })}</li>
            ) : null}
            <li>
              {t.creators} {fillCopy(t.creatorsHire, { fee: percent(fees.hire_creator_bps, locale) })}
            </li>
          </ul>
        )}
        {full ? null : (
          <p className={s.centerLink}>
            <Link prefetch={false} className={s.textLink} href={sitePath('/fees', locale)}>
              {t.all}
              <Glyph name="arrow" size={18} className={s.arrow} />
            </Link>
          </p>
        )}
      </div>
    </section>
  );
}
