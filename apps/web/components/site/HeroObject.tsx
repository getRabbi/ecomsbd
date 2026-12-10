import { money } from '@/lib/network';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import s from './site.module.css';

/**
 * WP-S2: the hero's object — decorative, `aria-hidden`, HTML + CSS 3D only.
 * A creator's video on a phone carries a lower-third (product, price, code);
 * an order lifts out of it, travels a curved `offset-path` onto the seller's
 * card, which turns Confirmed → Delivered and shows the commission. One 7 s
 * loop on transform and opacity; it pauses off screen (`Motion`), and under
 * reduced motion or Save-Data it rests on its final state. Generic names only
 * ("Your shop", "@creator"), so it carries no sample-data label.
 */

const PRICE_PAISA = 185_000;
const COMMISSION_PAISA = 18_000;

export function HeroObject({
  locale,
  emphasis,
}: {
  locale: SiteLocale;
  /** `/sell` leans on the seller's card, `/earn` on the creator's phone. */
  emphasis?: 'seller' | 'creator';
}) {
  const t = siteCopy[locale].hero.object;
  return (
    <div className={s.object} data-loop="" data-emphasis={emphasis} aria-hidden="true">
      <div className={s.objStage}>
        <div className={s.phone}>
          <div className={s.phoneScreen}>
            <span className={s.vidScene} />
            <span className={s.vidPerson} />
            <span className={s.vidTop}>
              <span className={s.vidAvatar} />
              {t.handle}
            </span>
            <span className={s.lowerThirdObj}>
              <span className={s.ltThumb} />
              <span className={s.ltText}>
                <strong>{t.product}</strong>
                <span>{money(PRICE_PAISA, locale)}</span>
              </span>
              <span className={s.ltCode}>{t.code}</span>
            </span>
            <span className={s.vidBar}>
              <span />
            </span>
          </div>
        </div>
        <div className={s.orderFly}>
          <span className={s.orderDot} />
          <span className={s.orderText}>
            <strong>{t.newOrder}</strong>
            <span>
              {t.codeLabel} {t.code}
            </span>
          </span>
        </div>
        <div className={s.shopCard}>
          <span className={s.shopHead}>
            <span className={s.shopMark} />
            {t.shop}
          </span>
          <span className={s.shopRow}>
            <span>{t.product}</span>
            <span className={s.num}>{money(PRICE_PAISA, locale)}</span>
          </span>
          <span className={s.shopStatus}>
            <span className={s.stConfirmed}>{t.confirmed}</span>
            <span className={s.stDelivered}>{t.delivered}</span>
          </span>
          <span className={s.shopCommission}>
            +{money(COMMISSION_PAISA, locale)} {t.commission}
          </span>
        </div>
      </div>
    </div>
  );
}
