import Link from 'next/link';
import type { ReactNode } from 'react';

import { courierName } from '@/lib/couriers';
import { percent } from '@/lib/network';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { creatorSignupHref, siteCouriers, type SiteConfig } from '@/lib/site-config';
import { fillCopy, listWords, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';
import { STATIC_SITE } from '@/lib/site-static';

import { Bento } from './BentoCard';
import { Door, type Role } from './Door';
import { FAQ } from './FAQ';
import { FeeTable } from './FeeTable';
import { FinalDoors } from './FinalDoors';
import { FlowScrub } from './FlowScrub';
import { Glyph } from './glyphs';
import { HeroObject } from './HeroObject';
import { LaptopFrame } from './LaptopFrame';
import { EarnRef } from './live';
import { PageHead, payoutAnswer, type FaqItem } from './parts';
import { PlacementStage } from './PlacementStage';
import { SiteShell } from './SiteChrome';
import { SplitToggle } from './SplitToggle';
import s from './site.module.css';

/**
 * WP-S3/S2: the role pages of ecomsbd.com — `/sell`, `/earn` and
 * `/how-it-works` (and their `/bn` twins), built from the home's parts. A role
 * page opens on its own door, enlarged, beside the hero object leaning to that
 * side; every claim reads the same site config.
 */

function RoleHero({
  role,
  locale,
  config,
  title,
  href,
  extra,
}: {
  role: Role;
  locale: SiteLocale;
  config: SiteConfig;
  title: string;
  href?: string;
  extra?: ReactNode;
}) {
  return (
    <section className={`${s.hero} ${s.roleHero}`} aria-labelledby={`door-${role}-title`}>
      <div className={`${s.wrap} ${s.roleHeroGrid}`}>
        <Door
          role={role}
          locale={locale}
          config={config}
          position="hero"
          variant="large"
          heading="h1"
          title={title}
          href={href}
          extra={extra}
        />
        <div className={s.heroObjectCol} data-hero-col="object">
          <HeroObject locale={locale} emphasis={role} />
        </div>
      </div>
    </section>
  );
}

// ----------------------------------------------------------------- /sell ---

function sellFaq(locale: SiteLocale, config: SiteConfig): FaqItem[] {
  const t = siteCopy[locale].faq;
  const known = siteCouriers(config);
  const couriers = listWords(known.map((c) => courierName(c)), locale);
  return [
    config.money.escrow_live ? payoutAnswer(t.pay.q, t.pay.escrow, siteCopy[locale].payout.payEscrow, config, locale) : { q: t.pay.q, a: t.pay.direct },
    t.returns,
    ...(known.length ? [{ q: t.couriers.q, a: fillCopy(t.couriers.a, { couriers }) }] : []),
    t.customers,
    ...(config.pricing ? [{ q: t.fee.q, a: fillCopy(t.fee.a, { fee: percent(config.pricing.seller_fee_bps, locale) }) }] : []),
  ];
}

export async function SellPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].sellPage;
  return (
    <SiteShell locale={locale} config={config} path="/sell">
      <RoleHero
        role="seller"
        locale={locale}
        config={config}
        title={t.title}
        extra={
          <Link prefetch={false} className={s.textLink} href={sitePath('/fees', locale)}>
            {t.feesLink}
            <Glyph name="arrow" size={18} className={s.arrow} />
          </Link>
        }
      />
      <FlowScrub locale={locale} config={config} />
      <Bento locale={locale} config={config} detail />
      <PlacementStage locale={locale} config={config} seller />
      <LaptopFrame locale={locale} />
      <FeeTable locale={locale} config={config} />
      <FAQ locale={locale} items={sellFaq(locale, config)} title={t.faqTitle} />
      <FinalDoors locale={locale} config={config} roles={['seller']} />
    </SiteShell>
  );
}

// ----------------------------------------------------------------- /earn ---

function earnFaq(locale: SiteLocale, config: SiteConfig): FaqItem[] {
  const t = siteCopy[locale].earnPage.faq;
  const home = siteCopy[locale].faq;
  return [
    ...(config.pricing?.creator_fee_bps === 0 ? [payoutAnswer(t.fee.q, t.fee.a, siteCopy[locale].payout.earnFaq, config, locale)] : []),
    { q: t.paid.q, a: config.money.escrow_live ? t.paid.escrow : t.paid.direct },
    t.returns,
    t.customers,
    { q: home.join.q, a: home.join.a },
  ];
}

export async function EarnPage({ locale, refCode }: { locale: SiteLocale; refCode?: string | null }) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].earnPage;
  const href = creatorSignupHref(refCode);
  return (
    <SiteShell locale={locale} config={config} path="/earn">
      <RoleHero
        role="creator"
        locale={locale}
        config={config}
        title={t.title}
        href={href}
        extra={
          config.market.public ? (
            <Link prefetch={false} className={s.textLink} href={sitePath('/deals', locale)}>
              {t.dealsLink}
              <Glyph name="arrow" size={18} className={s.arrow} />
            </Link>
          ) : null
        }
      />
      <FlowScrub locale={locale} config={config} />
      <PlacementStage locale={locale} config={config} />
      <SplitToggle locale={locale} config={config} initial="creator" />
      <FAQ locale={locale} items={earnFaq(locale, config)} title={t.faqTitle} />
      <FinalDoors locale={locale} config={config} roles={['creator']} creatorHref={href} />
      {STATIC_SITE ? <EarnRef /> : null}
    </SiteShell>
  );
}

// --------------------------------------------------------- /how-it-works ---

export async function HowPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].howPage;
  return (
    <SiteShell locale={locale} config={config} path="/how-it-works">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <FlowScrub locale={locale} config={config} full />
      <PlacementStage locale={locale} config={config} />
      <Bento locale={locale} config={config} detail />
      <FinalDoors locale={locale} config={config} />
    </SiteShell>
  );
}
