
import { getSiteConfig, perRequest } from '@/lib/site-api';
import type { SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';
import { keepLastWords } from '@/lib/site-text';

import { Bento } from './BentoCard';
import { Door } from './Door';
import { FAQ } from './FAQ';
import { FeeTable } from './FeeTable';
import { FinalDoors } from './FinalDoors';
import { FlowScrub } from './FlowScrub';
import { Glyph } from './glyphs';
import { HeroObject } from './HeroObject';
import { LaptopFrame } from './LaptopFrame';
import { PlacementStage } from './PlacementStage';
import { SiteShell } from './SiteChrome';
import { SplitToggle } from './SplitToggle';
import s from './site.module.css';

/**
 * WP-S2: ecomsbd.com (`/`, rewritten to `/ecomsbd`) and `/bn` — "Two doors".
 * A seller and a creator each find their door in the first screen; the page
 * then follows one order, shows the placements, the four ways to work, what
 * each side gets, the business dashboard, fees and questions, and ends on
 * the doors again. Every status reads the site config.
 */

function HeroDoors({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].hero;
  return (
    <section className={s.hero} aria-labelledby="hero-title">
      <div className={s.wrap}>
        <div className={s.heroHead}>
          <p className={s.eyebrow} data-hero="what">
            {t.eyebrow}
          </p>
          <h1 className={s.h1} id="hero-title">
            {keepLastWords(t.title)}
          </h1>
          <p className={s.heroSub} data-hero="lead">
            {keepLastWords(t.sub)}
          </p>
          {/* Phones: both doors are a scroll away, so the first screen gets a button for each. */}
          <div className={s.jumpRow} role="group" aria-label={t.jumpLabel}>
            <a className={s.btn} href="#door-seller" data-cta="seller" data-cta-pos="mobile_row" data-hero-cta="seller">
              {t.seller.jump}
              <Glyph name="down" size={18} />
            </a>
            <a
              className={s.btnDark}
              href="#door-creator"
              data-cta="creator"
              data-cta-pos="mobile_row"
              data-hero-cta="creator"
            >
              {t.creator.jump}
              <Glyph name="down" size={18} />
            </a>
          </div>
        </div>
        <div className={s.heroDoors}>
          <Door role="seller" locale={locale} config={config} position="hero" />
          <div className={s.heroObjectCol} data-hero-col="object">
            <HeroObject locale={locale} />
          </div>
          <Door role="creator" locale={locale} config={config} position="hero" />
        </div>
      </div>
    </section>
  );
}

/** The home's six questions, Bangla first. */
export function homeFaq(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].faq;
  return [
    t.what,
    { q: t.pay.q, a: config.money.escrow_live ? t.pay.escrow : t.pay.direct },
    t.returns,
    t.customers,
    t.start,
    { q: t.join.q, a: config.market.creator_signup === 'OPEN' ? t.join.open : t.join.closed },
  ];
}

export async function SiteHome({ locale }: { locale: SiteLocale }) {
  // Rendered per request (and cached at the edge), never baked in at build time.
  await perRequest();
  const config = await getSiteConfig();
  return (
    <SiteShell locale={locale} config={config} path="/">
      <HeroDoors locale={locale} config={config} />
      <FlowScrub locale={locale} config={config} />
      <PlacementStage locale={locale} config={config} />
      <Bento locale={locale} config={config} />
      <SplitToggle locale={locale} config={config} />
      <LaptopFrame locale={locale} />
      <FeeTable locale={locale} config={config} />
      <FAQ locale={locale} items={homeFaq(locale, config)} title={siteCopy[locale].faq.title} />
      <FinalDoors locale={locale} config={config} />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@graph': [
              {
                '@type': 'Organization',
                '@id': 'https://ecomsbd.com/#org',
                name: 'ecomsbd',
                url: 'https://ecomsbd.com/',
                logo: 'https://ecomsbd.com/brand/logo-mark.png',
              },
              {
                '@type': 'WebSite',
                '@id': 'https://ecomsbd.com/#site',
                name: 'ecomsbd',
                url: 'https://ecomsbd.com/',
                inLanguage: ['bn-BD', 'en'],
                publisher: { '@id': 'https://ecomsbd.com/#org' },
              },
            ],
          }),
        }}
      />
    </SiteShell>
  );
}
