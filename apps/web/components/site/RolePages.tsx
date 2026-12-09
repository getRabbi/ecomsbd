import Link from 'next/link';
import { connection } from 'next/server';

import { courierName } from '@/lib/couriers';
import { percent } from '@/lib/network';
import { getSiteConfig } from '@/lib/site-api';
import { creatorSignupHref, paidWorkLive, siteCouriers, workModes, type SiteConfig } from '@/lib/site-config';
import { fillCopy, listWords, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import { FaqSection, Fees, PageHead, SectionHead, Status } from './parts';
import { SELLER_SIGNUP, SiteShell } from './SiteChrome';
import { Business, faqItems, How, LiveStrips, Modes, PlacementSection, RoleSteps, stepNumber, Trust } from './SiteHome';
import { FlowPreview, HireTimeline, PreviewChip } from './Specimens';
import s from './site.module.css';

/**
 * WP-S3: the role pages of ecomsbd.com — `/sell`, `/earn` and `/how-it-works`
 * (and their `/bn` twins). Built from the home's sections, so every claim
 * reads the same site config: a feature that is not LIVE says so.
 */

function StepsSection({
  locale,
  config,
  role,
  eyebrow,
  title,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  role: 'seller' | 'creator';
  eyebrow: string;
  title: string;
}) {
  return (
    <section className={`${s.section} ${s.rule}`} aria-labelledby="steps-title" id="steps">
      <div className={s.wrap}>
        <SectionHead eyebrow={eyebrow} title={title} id="steps-title" />
        <RoleSteps locale={locale} config={config} role={role} />
      </div>
    </section>
  );
}

// ----------------------------------------------------------------- /sell ---

function sellFaq(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].faq;
  const known = siteCouriers(config);
  const couriers = listWords(known.map((c) => courierName(c)), locale);
  return [
    { q: t.pay.q, a: config.money.escrow_live ? t.pay.escrow : t.pay.direct },
    t.returns,
    ...(known.length ? [{ q: t.couriers.q, a: fillCopy(t.couriers.a, { couriers }) }] : []),
    t.customers,
    t.plan,
  ];
}

export async function SellPage({ locale }: { locale: SiteLocale }) {
  await connection();
  const config = await getSiteConfig();
  const t = siteCopy[locale].sellPage;
  return (
    <SiteShell locale={locale} config={config} path="/sell">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead}>
        <a className={s.btn} href={SELLER_SIGNUP} data-cta="seller">
          <Glyph name="store" size={20} />
          {siteCopy[locale].hero.seller.cta}
        </a>
        <Link prefetch={false} className={s.textLink} href={sitePath('/fees', locale)}>
          {t.feesLink}
          <Glyph name="arrow" size={18} className={s.arrow} />
        </Link>
      </PageHead>
      <StepsSection locale={locale} config={config} role="seller" eyebrow={t.stepsEyebrow} title={t.stepsTitle} />
      <Modes locale={locale} config={config} />
      <PlacementSection locale={locale} config={config} />
      <Trust locale={locale} config={config} />
      <Business locale={locale} />
      <Fees locale={locale} config={config} />
      <FaqSection
        locale={locale}
        items={sellFaq(locale, config)}
        eyebrow={siteCopy[locale].faq.eyebrow}
        title={t.faqTitle}
      />
    </SiteShell>
  );
}

// ----------------------------------------------------------------- /earn ---

function earnFaq(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].earnPage.faq;
  const home = siteCopy[locale].faq;
  return [
    ...(config.fees ? [{ q: t.fee.q, a: fillCopy(t.fee.a, { fee: percent(config.fees.hire_creator_bps, locale) }) }] : []),
    { q: t.paid.q, a: config.money.escrow_live ? t.paid.escrow : t.paid.direct },
    t.returns,
    t.customers,
    { q: home.join.q, a: config.market.creator_signup === 'OPEN' ? home.join.open : home.join.closed },
  ];
}

function EarnWays({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].earnPage;
  const fee = config.fees ? percent(config.fees.hire_creator_bps, locale) : null;
  const ways = [
    { key: 'commission', copy: t.ways.commission, state: workModes(config).commission, fee: t.ways.commission.fee },
    {
      key: 'hire',
      copy: t.ways.hire,
      state: paidWorkLive(config) ? ('LIVE' as const) : ('EARLY_ACCESS' as const),
      fee: fee ? fillCopy(t.ways.hire.fee, { fee }) : null,
    },
  ];
  return (
    <section className={`${s.section} ${s.band}`} aria-labelledby="ways-title" id="ways">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.waysEyebrow} title={t.waysTitle} id="ways-title" />
        <div className={s.modes}>
          {ways.map((way) => (
            <article className={s.mode} key={way.key} aria-labelledby={`way-${way.key}`}>
              <div className={s.modeTop}>
                <h3 className={s.h3} id={`way-${way.key}`}>
                  {way.copy.name}
                </h3>
                <Status value={way.state} locale={locale} />
              </div>
              <p className={s.body}>{way.copy.body}</p>
              {way.fee ? <p className={s.wayFee}>{way.fee}</p> : null}
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

function GettingPaid({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].earnPage;
  const lines = [
    t.paid.hold,
    config.money.escrow_live ? t.paid.escrow : t.paid.direct,
    t.paid.returns,
    ...(config.hire.enabled ? [t.paid.hire] : []),
  ];
  return (
    <section className={s.section} aria-labelledby="paid-title" id="paid">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.paidEyebrow} title={t.paidTitle} id="paid-title" />
        <ul className={s.checkList}>
          {lines.map((line) => (
            <li key={line}>
              <Glyph name="check" size={18} />
              {line}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export async function EarnPage({ locale, refCode }: { locale: SiteLocale; refCode?: string | null }) {
  await connection();
  const config = await getSiteConfig();
  const t = siteCopy[locale].earnPage;
  const hero = siteCopy[locale].hero.creator;
  const open = config.market.creator_signup === 'OPEN';
  return (
    <SiteShell locale={locale} config={config} path="/earn">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead}>
        <a className={s.btnDark} href={creatorSignupHref(refCode)} data-cta="creator">
          <Glyph name="play" size={20} />
          {open ? hero.cta : hero.ctaEarly}
        </a>
        {config.market.public ? (
          <Link prefetch={false} className={s.textLink} href={sitePath('/deals', locale)}>
            {t.dealsLink}
            <Glyph name="arrow" size={18} className={s.arrow} />
          </Link>
        ) : null}
        <span className={s.small}>{open ? hero.note : hero.noteEarly}</span>
      </PageHead>
      <EarnWays locale={locale} config={config} />
      <StepsSection locale={locale} config={config} role="creator" eyebrow={t.stepsEyebrow} title={t.stepsTitle} />
      <PlacementSection locale={locale} config={config} />
      <GettingPaid locale={locale} config={config} />
      <LiveStrips locale={locale} config={config} />
      <FaqSection
        locale={locale}
        items={earnFaq(locale, config)}
        eyebrow={siteCopy[locale].faq.eyebrow}
        title={t.faqTitle}
        band
      />
    </SiteShell>
  );
}

// --------------------------------------------------------- /how-it-works ---

function Timeline({ locale, steps }: { locale: SiteLocale; steps: { title: string; body: string }[] }) {
  return (
    <ol className={s.flowSteps}>
      {steps.map((step, index) => (
        <li key={step.title}>
          <span className={s.stepNum}>{stepNumber(index, locale)}</span>
          <h3 className={s.h3}>{step.title}</h3>
          <p className={s.body}>{step.body}</p>
        </li>
      ))}
    </ol>
  );
}

export async function HowPage({ locale }: { locale: SiteLocale }) {
  await connection();
  const config = await getSiteConfig();
  const t = siteCopy[locale].howPage;
  const dealSteps = [
    ...t.deal,
    { title: t.dealPaid.title, body: config.money.escrow_live ? t.dealPaid.escrow : t.dealPaid.direct },
  ];
  return (
    <SiteShell locale={locale} config={config} path="/how-it-works">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <section className={`${s.section} ${s.rule}`} aria-labelledby="deal-title" id="deal">
        <div className={`${s.wrap} ${s.flowSplit}`}>
          <div>
            <div className={s.statusHead}>
              <SectionHead eyebrow={t.dealEyebrow} title={t.dealTitle} id="deal-title" />
              <Status value={workModes(config).commission} locale={locale} />
            </div>
            <Timeline locale={locale} steps={dealSteps} />
          </div>
          <div className={s.flowSide}>
            <FlowPreview locale={locale} />
          </div>
        </div>
      </section>
      <section className={`${s.section} ${s.band}`} aria-labelledby="hire-title" id="hire">
        <div className={`${s.wrap} ${s.flowSplit}`}>
          <div>
            <div className={s.statusHead}>
              <SectionHead eyebrow={t.hireEyebrow} title={t.hireTitle} id="hire-title" />
              <Status value={paidWorkLive(config) ? 'LIVE' : 'EARLY_ACCESS'} locale={locale} />
            </div>
            <Timeline locale={locale} steps={t.hire} />
          </div>
          <div className={s.flowSide}>
            <div className={s.well}>
              <div className={s.wellHead}>
                <PreviewChip locale={locale} />
              </div>
              <HireTimeline locale={locale} />
            </div>
          </div>
        </div>
      </section>
      <How locale={locale} config={config} eyebrow={t.rolesEyebrow} title={t.rolesTitle} more={false} />
      <Trust locale={locale} config={config} />
      <FaqSection
        locale={locale}
        items={faqItems(locale, config)}
        eyebrow={siteCopy[locale].faq.eyebrow}
        title={siteCopy[locale].faq.title}
        band
      />
    </SiteShell>
  );
}
