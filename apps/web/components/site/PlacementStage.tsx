import { money, toBangla } from '@/lib/network';
import { placementCopy, SCENES, type PlacementScene } from '@/lib/placements';
import { paidWorkLive, pricingModels, type SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { RequestAccess, SectionHead } from './parts';
import { Placements } from './Placements';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S2: "Exactly where your brand sits in the video" — the dark section. A
 * held 16:9 frame where the placements appear in turn as the page scrolls
 * (tabs for click and keyboard), then the pricing models, each with its status
 * from the site config. `/earn` and `/how-it-works` show the six overlays;
 * `seller` (`/sell`, fees P1) shows every format, in words for the shop.
 */

const SAMPLE_PRICE_PAISA = 185_000;
const OVERLAYS: readonly PlacementScene[] = ['midroll', 'lowerThird', 'corner', 'topBanner', 'endCard', 'short'];

export function PlacementStage({
  locale,
  config,
  seller = false,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  seller?: boolean;
}) {
  const t = siteCopy[locale].placements;
  const models = pricingModels(config);
  const digits = (text: string) => (locale === 'bn' ? toBangla(text) : text);
  return (
    <section className={`${s.section} ${s.toneDark} ${s.placeSection}`} aria-labelledby="placements-title" id="placements" data-dark="">
      <Placements
        scroll
        className={s.wrap}
        scenes={seller ? SCENES : OVERLAYS}
        items={seller ? placementCopy[locale].scenes : t.items}
        head={
          <SectionHead
            eyebrow={t.eyebrow}
            title={t.title}
            lead={t.lead}
            id="placements-title"
            extra={
              paidWorkLive(config) ? null : (
                <span className={s.statusRow}>
                  <StatusBadge value="EARLY_ACCESS" locale={locale} feature="paid_work" />
                  <RequestAccess value="EARLY_ACCESS" feature="campaign" locale={locale} />
                </span>
              )
            }
          />
        }
        label={t.tabsLabel}
        copy={placementCopy[locale].frame}
        price={money(SAMPLE_PRICE_PAISA, locale)}
        time={{ at: digits('2:31'), total: digits('8:04') }}
        segment={digits('2:10–3:05')}
      />
      <div className={s.wrap}>
        <p className={s.modelsTitle}>{t.pricingTitle}</p>
        <ul className={s.models}>
          {(['flat', 'cpm', 'cpc', 'delivered'] as const).map((key) => (
            <li className={s.model} key={key}>
              <span className={s.modelName}>{t.pricing[key].name}</span>
              <p>{t.pricing[key].body}</p>
              <StatusBadge value={models[key]} locale={locale} feature={key} />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
