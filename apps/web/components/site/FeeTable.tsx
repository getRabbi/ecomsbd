import Link from 'next/link';

import { paidWorkLive, workModes, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import { LiveEarly } from './live';
import { SectionHead } from './parts';
import { Offers, PriceText } from './prices';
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
  if (!config.pricing) return null;
  const t = siteCopy[locale].fees;
  const payout = siteCopy[locale].payout;
  const full = variant === 'full';
  const home = variant === 'home';
  const dealsEarly = workModes(config).commission !== 'LIVE';
  const hiresEarly = !paidWorkLive(config);
  const earlyNote = dealsEarly && hiresEarly ? t.earlyBoth : dealsEarly ? t.earlyDeals : hiresEarly ? t.earlyHires : null;
  const rows = [
    { key: 'seller', name: t.seller, price: <PriceText text="{fee}" />, note: t.sellerNote },
    { key: 'creator', name: t.creator, price: <PriceText text="{creator}" />, note: <PriceText text={t.creatorNote} payout={payout.creatorNote} /> },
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
                <PriceText text={t.oneLine} payout={payout.oneLine} />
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
        <Offers title={t.offers} until={t.until} />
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
