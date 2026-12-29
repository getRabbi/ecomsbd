import Link from 'next/link';

import { percent } from '@/lib/network';
import { paidWorkLive, workModes, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';
import { STATIC_SITE } from '@/lib/site-static';

import { Glyph } from './glyphs';
import { LiveEarly, LiveFee, LiveOffers } from './live';
import { Payout, SectionHead } from './parts';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * Fees program P6: the one fee table, from the Pricing Book in the site config: the seller's
 * fee on top, the creator's, and the free Workstation. `short` (the home and `/sell`) links
 * to `/fees`; `full` is `/fees`. One early-access note, never a badge per row.
 */
export function FeeTable({
  locale,
  config,
  variant = 'short',
}: {
  locale: SiteLocale;
  config: SiteConfig;
  /** `home` (S4): no notes; on phones the whole table folds to one line. */
  variant?: 'short' | 'full' | 'home';
}) {
  const pricing = config.pricing;
  if (!pricing) return null;
  const t = siteCopy[locale].fees;
  const payout = siteCopy[locale].payout;
  const full = variant === 'full';
  const home = variant === 'home';
  const dealsEarly = workModes(config).commission !== 'LIVE';
  const hiresEarly = !paidWorkLive(config);
  const earlyNote = dealsEarly && hiresEarly ? t.earlyBoth : dealsEarly ? t.earlyDeals : hiresEarly ? t.earlyHires : null;
  // The static site: the build's fee until the live config answers.
  const fee = (who: 'seller_fee_bps' | 'creator_fee_bps') =>
    STATIC_SITE ? <LiveFee who={who} initial={percent(pricing[who], locale)} locale={locale} /> : percent(pricing[who], locale);
  const rows = [
    { key: 'seller', name: t.seller, price: fee('seller_fee_bps'), note: t.sellerNote },
    { key: 'creator', name: t.creator, price: fee('creator_fee_bps'), note: <Payout free={t.creatorNote} fee={payout.creatorNote} config={config} locale={locale} /> },
    { key: 'workstation', name: t.workstation, price: t.free, note: t.workstationNote },
  ];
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
                <Payout
                  free={t.oneLine}
                  fee={payout.oneLine}
                  config={config}
                  locale={locale}
                  values={{ fee: percent(pricing.seller_fee_bps, locale), creator: percent(pricing.creator_fee_bps, locale) }}
                />
              </span>
            </span>
            <Glyph name="arrow" size={18} />
          </Link>
        ) : null}
        {full ? null : <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="fees-title" center />}
        {earlyNote && !home ? (
          <LiveEarly>
            <p className={s.feeNote}>
              <StatusBadge value="EARLY_ACCESS" locale={locale} feature={dealsEarly ? 'commission' : 'paid_work'} />
              {earlyNote}
            </p>
          </LiveEarly>
        ) : null}
        <div className={s.plans}>
          {rows.map((row) => (
            <article className={s.plan} key={row.key} data-fee={row.key} aria-labelledby={`fee-${row.key}`}>
              <h3 className={s.planName} id={`fee-${row.key}`}>
                {row.name}
              </h3>
              <p className={s.price}>
                <strong>{row.price}</strong>
              </p>
              <p className={s.body}>{row.note}</p>
            </article>
          ))}
        </div>
        <LiveOffers locale={locale} initial={config.offers} title={t.offers} until={t.until} />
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
