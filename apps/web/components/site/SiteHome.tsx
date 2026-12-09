import Link from 'next/link';
import { connection } from 'next/server';

import { courierName } from '@/lib/couriers';
import { money, number, toBangla } from '@/lib/network';
import { getLiveStrips, getSiteConfig } from '@/lib/site-api';
import {
  comingSoonProtections,
  liveProtections,
  paidWorkLive,
  pricingModels,
  siteCouriers,
  workModes,
  type SiteConfig,
  type TrustKey,
} from '@/lib/site-config';
import {
  fillCopy,
  listWords,
  PLATFORM_NAMES,
  siteCopy,
  sitePath,
  type SiteCopy,
  type SiteLocale,
} from '@/lib/site-copy';

import { Glyph, type GlyphName } from './glyphs';
import { courierList, Fees, FaqSection, RequestAccess, SectionHead, Status } from './parts';
import { Tabs } from './interactive';
import { Placements } from './Placements';
import { CREATOR_SIGNUP, SELLER_SIGNUP, SiteShell } from './SiteChrome';
import {
  BidTable,
  CreatorCard,
  DashboardPreview,
  DealSpecimen,
  FlowPreview,
  HireTimeline,
  LiveDealCard,
  PreviewChip,
  SAMPLE,
  SwarmSlots,
} from './Specimens';
import s from './site.module.css';

/**
 * WP-S1: ecomsbd.com (`/`, rewritten to `/ecomsbd`) and `/bn`. Every section
 * reads the site config: each feature is LIVE, EARLY_ACCESS (built, opening in
 * stages) or COMING_SOON (not built or blocked), and the protections list
 * shows only what is live.
 */

// ---------------------------------------------------------------- hero ---

function Hero({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].hero;
  const creatorOpen = config.market.creator_signup === 'OPEN';
  const counts = [
    config.counts.live_deals !== null ? fillCopy(t.counts.deals, { n: number(config.counts.live_deals, locale) }) : null,
    config.counts.creators !== null ? fillCopy(t.counts.creators, { n: number(config.counts.creators, locale) }) : null,
  ].filter((line): line is string => line !== null);
  return (
    <section className={s.hero} aria-labelledby="hero-title">
      <div className={`${s.wrap} ${s.heroGrid}`}>
        <div className={s.heroCopy}>
          <p className={s.heroWhat} data-hero="what">
            {t.what}
          </p>
          <h1 className={s.display} id="hero-title">
            {t.title}
          </h1>
          <p className={s.heroLead} data-hero="lead">
            {t.lead}
          </p>
          <div className={s.heroCtas}>
            <a className={s.btn} href={SELLER_SIGNUP} data-hero-cta="seller" data-cta="seller">
              <Glyph name="store" size={20} />
              {t.seller.cta}
            </a>
            <a className={s.btnDark} href={CREATOR_SIGNUP} data-hero-cta="creator" data-cta="creator">
              <Glyph name="play" size={20} />
              {creatorOpen ? t.creator.cta : t.creator.ctaEarly}
            </a>
          </div>
          <ul className={s.heroNotes}>
            <li>{t.seller.note}</li>
            <li>{creatorOpen ? t.creator.note : t.creator.noteEarly}</li>
            {counts.map((line) => (
              <li className={s.countItem} key={line}>
                {line}
              </li>
            ))}
          </ul>
        </div>
        <div className={s.heroPreview}>
          <FlowPreview locale={locale} />
        </div>
      </div>
    </section>
  );
}

// -------------------------------------------------------- how it works ---

/** "01", "02"… in the page's digits. */
export function stepNumber(index: number, locale: SiteLocale): string {
  return number(index + 1, locale).padStart(2, locale === 'bn' ? '০' : '0');
}

/** One role's three starting steps; `{couriers}` names only couriers that are on. */
export function RoleSteps({
  locale,
  config,
  role,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  role: 'seller' | 'creator';
}) {
  const t = siteCopy[locale].how;
  const couriers = courierList(config, locale);
  const list: SiteCopy['how']['seller'] = t[role];
  const note = role === 'creator' ? (config.money.escrow_live ? t.payEscrow : t.payDirect) : undefined;
  return (
    <>
      <ol className={s.steps}>
        {list.map((step, index) => (
          <li className={s.step} key={step.title}>
            <span className={s.stepNum}>{stepNumber(index, locale)}</span>
            <h3 className={s.h3}>{step.title}</h3>
            <p className={s.body}>{fillCopy(step.body, { couriers })}</p>
          </li>
        ))}
      </ol>
      {note ? <p className={s.stepNote}>{note}</p> : null}
    </>
  );
}

export function How({
  locale,
  config,
  eyebrow,
  title,
  more = true,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  eyebrow?: string;
  title?: string;
  more?: boolean;
}) {
  const t = siteCopy[locale].how;
  return (
    <section className={`${s.section} ${s.rule}`} aria-labelledby="how-title" id="how">
      <div className={s.wrap}>
        <Tabs
          label={title ?? t.title}
          headClassName={s.headRow}
          head={<SectionHead eyebrow={eyebrow ?? t.eyebrow} title={title ?? t.title} id="how-title" />}
          listClassName={s.tabList}
          tabClassName={s.tab}
          tabs={[
            { key: 'seller', label: t.tabs.seller, panel: <RoleSteps locale={locale} config={config} role="seller" /> },
            {
              key: 'creator',
              label: t.tabs.creator,
              panel: <RoleSteps locale={locale} config={config} role="creator" />,
            },
          ]}
        />
        {more ? (
          <div className={s.howMore}>
            <Link prefetch={false} className={s.textLink} href={sitePath('/how-it-works', locale)}>
              {t.more}
              <Glyph name="arrow" size={18} className={s.arrow} />
            </Link>
          </div>
        ) : null}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- modes ---

export function Modes({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].modes;
  const status = workModes(config);
  const specimens = {
    commission: <DealSpecimen locale={locale} />,
    campaign: <BidTable locale={locale} verified={config.verified_platforms} />,
    direct: <HireTimeline locale={locale} />,
    swarm: <SwarmSlots locale={locale} />,
  };
  const keys = ['commission', 'campaign', 'direct', 'swarm'] as const;
  return (
    <section className={`${s.section} ${s.band}`} aria-labelledby="modes-title" id="ways">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="modes-title" />
        <div className={s.modes}>
          {keys.map((key) => (
            <article className={s.mode} key={key} aria-labelledby={`mode-${key}`}>
              <div className={s.modeTop}>
                <h3 className={s.h3} id={`mode-${key}`}>
                  {t.items[key].name}
                </h3>
                <Status value={status[key]} locale={locale} />
              </div>
              <p className={s.body}>{t.items[key].body}</p>
              <dl className={s.modePay}>
                <dt>{t.payLabel}</dt>
                <dd>{t.items[key].pay}</dd>
              </dl>
              <RequestAccess value={status[key]} feature={key} locale={locale} />
              <div className={s.well}>
                <div className={s.wellHead}>
                  <PreviewChip locale={locale} />
                </div>
                {specimens[key]}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

// ----------------------------------------------------------- placements ---

export function PlacementSection({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].placements;
  const models = pricingModels(config);
  const digits = (text: string) => (locale === 'bn' ? toBangla(text) : text);
  return (
    <section className={`${s.section} ${s.dark}`} aria-labelledby="placements-title" id="placements">
      <div className={s.wrap}>
        <Placements
          head={
            <SectionHead
              eyebrow={t.eyebrow}
              title={t.title}
              lead={t.lead}
              id="placements-title"
              extra={
                paidWorkLive(config) ? null : (
                  <span className={s.statusRow}>
                    <Status value="EARLY_ACCESS" locale={locale} />
                    <RequestAccess value="EARLY_ACCESS" feature="campaign" locale={locale} />
                  </span>
                )
              }
            />
          }
          label={t.tabsLabel}
          items={t.items}
          frame={t.frame}
          shop={siteCopy[locale].hero.flow.shop}
          price={money(SAMPLE.pricePaisa, locale)}
          time={{ at: digits('2:31'), total: digits('8:04') }}
          segment={digits('2:10–3:05')}
        />
        <p className={s.modelsTitle}>{t.pricingTitle}</p>
        <div className={s.models}>
          {(['flat', 'cpm', 'cpc', 'delivered'] as const).map((key) => (
            <div className={s.model} key={key}>
              <span className={s.modelName}>{t.pricing[key].name}</span>
              <p>{t.pricing[key].body}</p>
              <span>
                <Status value={models[key]} locale={locale} />
              </span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- trust ---

const TRUST_ICONS: Record<TrustKey, GlyphName> = {
  delivered: 'truck',
  customers: 'user',
  verified: 'eye',
  hold: 'clock',
  disputes: 'scale',
  masked: 'mask',
  sealed: 'envelope',
  escrow: 'shield',
};

export function Trust({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].trust;
  const keys = liveProtections(config);
  if (!keys.length) return null;
  const platforms = listWords(
    config.verified_platforms.map((p) => PLATFORM_NAMES[p] ?? p),
    locale,
  );
  const soon = comingSoonProtections(config);
  const soonItems = [
    soon.escrow ? t.soonEscrow : null,
    soon.views.length
      ? fillCopy(t.soonViews, { platforms: listWords(soon.views.map((p) => PLATFORM_NAMES[p] ?? p), locale) })
      : null,
  ].filter((line): line is string => line !== null);
  return (
    <section className={s.section} aria-labelledby="trust-title" id="trust">
      <div className={`${s.wrap} ${s.trustGrid}`}>
        <div className={s.trustHead}>
          <SectionHead eyebrow={t.eyebrow} title={t.title} id="trust-title" />
        </div>
        <ul className={s.trustList}>
          {keys.map((key) => (
            <li className={s.trustItem} key={key}>
              <span className={s.trustIcon}>
                <Glyph name={TRUST_ICONS[key]} size={22} />
              </span>
              <h3>{fillCopy(t.items[key].title, { platforms })}</h3>
              <p>{t.items[key].body}</p>
            </li>
          ))}
        </ul>
        {soonItems.length ? (
          <p className={s.soonLine}>
            <Status value="COMING_SOON" locale={locale} />
            {soonItems.join(' · ')}
          </p>
        ) : null}
      </div>
    </section>
  );
}

// ---------------------------------------------------------- live strips ---

export async function LiveStrips({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  if (!config.market.public) return null;
  const t = siteCopy[locale].live;
  const { deals, creators } = await getLiveStrips();
  if (!deals.length && !creators.length) return null;
  return (
    <section className={`${s.section} ${s.band}`} aria-label={t.dealsTitle} id="live">
      <div className={s.wrap}>
        {deals.length ? (
          <div className={s.strip}>
            <div className={s.stripHead}>
              <h2 className={s.h3}>{t.dealsTitle}</h2>
              <Link prefetch={false} className={s.textLink} href={sitePath('/deals', locale)}>
                {t.dealsAll}
                <Glyph name="arrow" size={18} className={s.arrow} />
              </Link>
            </div>
            <div className={s.stripGrid}>
              {deals.map((deal) => (
                <LiveDealCard deal={deal} locale={locale} key={deal.slug} />
              ))}
            </div>
          </div>
        ) : null}
        {creators.length ? (
          <div className={s.strip}>
            <div className={s.stripHead}>
              <h2 className={s.h3}>{t.creatorsTitle}</h2>
              <Link prefetch={false} className={s.textLink} href={sitePath('/explore', locale)}>
                {t.creatorsAll}
                <Glyph name="arrow" size={18} className={s.arrow} />
              </Link>
            </div>
            <div className={s.stripGrid}>
              {creators.map((creator) => (
                <CreatorCard creator={creator} locale={locale} key={creator.handle} />
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}

// ------------------------------------------------------------- business ---

export function Business({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale].business;
  return (
    <section className={s.section} aria-labelledby="business-title" id="business">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="business-title" />
        <div className={s.bizGrid}>
          <div className={s.bizLists}>
            <div className={s.bizList}>
              <h3 className={s.h3}>{t.network.title}</h3>
              <ul>
                {t.network.items.map((item) => (
                  <li key={item}>
                    <Glyph name="check" size={18} />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
            <div className={`${s.bizList} ${s.bizListDim}`}>
              <h3 className={s.h3}>{t.dashboard.title}</h3>
              <ul>
                {t.dashboard.items.map((item) => (
                  <li key={item}>
                    <Glyph name="plus" size={18} />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>
          <div className={s.bizScreen}>
            <div className={s.screenLabel}>
              <PreviewChip locale={locale} shop />
            </div>
            <div className={s.turnOn}>
              <span className={s.turnOnText}>
                <strong>{t.dashboard.title}</strong>
                <span className={s.small}>{t.turnOnNote}</span>
              </span>
              <span className={s.toggle}>
                {t.turnOn}
                <span className={s.toggleTrack} aria-hidden="true" />
              </span>
            </div>
            <DashboardPreview locale={locale} />
          </div>
        </div>
        <div className={s.bizCta}>
          <a className={s.btn} href={SELLER_SIGNUP} data-cta="seller">
            {t.cta}
            <Glyph name="arrow" size={18} className={s.arrow} />
          </a>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ faq ---

export function faqItems(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].faq;
  const known = siteCouriers(config);
  const couriers = listWords(known.map((c) => courierName(c)), locale);
  const platforms = listWords(
    config.verified_platforms.map((p) => PLATFORM_NAMES[p] ?? p),
    locale,
  );
  return [
    t.what,
    { q: t.pay.q, a: config.money.escrow_live ? t.pay.escrow : t.pay.direct },
    t.returns,
    ...(known.length ? [{ q: t.couriers.q, a: fillCopy(t.couriers.a, { couriers }) }] : []),
    t.customers,
    t.plan,
    { q: t.join.q, a: config.market.creator_signup === 'OPEN' ? t.join.open : t.join.closed },
    ...(config.verified_platforms.length && config.hire.enabled
      ? [{ q: t.views.q, a: fillCopy(t.views.a, { platforms }) }]
      : []),
  ];
}

function Faq({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].faq;
  return <FaqSection locale={locale} items={faqItems(locale, config)} eyebrow={t.eyebrow} title={t.title} />;
}

// ----------------------------------------------------------------- page ---

export async function SiteHome({ locale }: { locale: SiteLocale }) {
  // Rendered per request (and cached at the edge), never baked in at build time.
  await connection();
  const config = await getSiteConfig();
  return (
    <SiteShell locale={locale} config={config} path="/">
      <Hero locale={locale} config={config} />
      <How locale={locale} config={config} />
      <Modes locale={locale} config={config} />
      <PlacementSection locale={locale} config={config} />
      <Trust locale={locale} config={config} />
      <LiveStrips locale={locale} config={config} />
      <Business locale={locale} />
      <Fees locale={locale} config={config} />
      <Faq locale={locale} config={config} />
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
