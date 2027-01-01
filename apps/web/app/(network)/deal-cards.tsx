import Link from 'next/link';

import {
  copy,
  fill,
  localPath,
  money,
  perDelivered,
  takeHref,
  title,
  toBangla,
  type DealCard,
  type NetLocale,
} from '@/lib/network';

import styles from './network.module.css';

/**
 * A deal card and the card grid (V5 WP-M1.4), shared by the server-rendered
 * network pages (`views.tsx`) and the static site's client shells (`shells.tsx`).
 */

export function Card({ deal, locale, orderCode }: { deal: DealCard; locale: NetLocale; orderCode?: string | null }) {
  const c = copy[locale];
  // On a storefront the shopper orders through the creator's link (WP-M2.3).
  const href = orderCode ? `/go/${orderCode}` : localPath(`/deals/${deal.slug}`, locale);
  if (orderCode) {
    return (
      <article className={styles.card}>
        <a href={href} tabIndex={-1} aria-hidden="true" className={deal.video_seconds ? styles.play : undefined}>
          {deal.image_urls[0] ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img className={styles.thumb} src={deal.image_urls[0]} alt="" loading="lazy" />
          ) : (
            <div className={styles.thumb} />
          )}
        </a>
        <div className={styles.cardBody}>
          <a href={href} className={styles.cardTitle}>
            {title(deal, locale)}
          </a>
          <span className={styles.muted}>
            {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
          </span>
          <a className={styles.button} href={href} rel="nofollow">
            {c.order}
          </a>
        </div>
      </article>
    );
  }
  return (
    <article className={styles.card}>
      <Link prefetch={false} href={href} tabIndex={-1} aria-hidden="true" className={deal.video_seconds ? styles.play : undefined}>
        {deal.image_urls[0] ? (
          // Presigned storage links; no image optimiser on this plan.
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.thumb} src={deal.image_urls[0]} alt="" loading="lazy" />
        ) : (
          <div className={styles.thumb} />
        )}
      </Link>
      <div className={styles.cardBody}>
        <Link prefetch={false} href={href} className={styles.cardTitle}>
          {title(deal, locale)}
        </Link>
        <span className={styles.muted}>
          {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
        </span>
        <span className={styles.earn}>{perDelivered(deal, locale)}</span>
        {deal.creators_earning_band ? (
          <span className={styles.muted}>
            {fill(c.creatorsEarning, { band: locale === 'bn' ? toBangla(deal.creators_earning_band) : deal.creators_earning_band })}
          </span>
        ) : null}
        <a className={styles.button} href={takeHref(deal.slug, locale)}>
          {c.takeDeal}
        </a>
      </div>
    </article>
  );
}

export function Grid({ deals, locale }: { deals: (DealCard & { order_code?: string | null })[]; locale: NetLocale }) {
  return (
    <div className={styles.grid}>
      {deals.map((deal) => (
        <Card key={deal.slug} deal={deal} locale={locale} orderCode={deal.order_code} />
      ))}
    </div>
  );
}
