
import { choosable } from '@/lib/plans';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { paidWorkLive, type SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { FAQ } from './FAQ';
import { FeeCalc } from './FeeCalc';
import { FreeList, PackTable, PlanTable } from './FeeNumbers';
import { FeeTable } from './FeeTable';
import { PageHead, SectionHead } from './parts';
import { PriceText, type FaqItem } from './prices';
import { SiteShell } from './SiteChrome';
import { SAMPLE } from './Specimens';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S1b: ecomsbd.com/fees and /bn/fees. The fee table is the home's, from the
 * site config; the explainer's examples are worked out from the same fees, so
 * no number on this page is typed by hand. Every price reads `usePrices()`
 * (`prices.tsx`). Without prices in the build the page explains the models and
 * shows no numbers.
 */

/** A sample hire price for the example: one video segment. */
const SAMPLE_HIRE_PAISA = 300_000;

function Explainer({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage;
  const payout = siteCopy[locale].payout;
  const example = (deal: number, text: string, fee?: string) => (config.pricing ? <PriceText text={text} payout={fee} deal={deal} /> : null);
  const cards = [
    {
      key: 'commission',
      name: t.models.commission.name,
      who: <PriceText text={t.models.commission.who} payout={payout.who} />,
      body: t.models.commission.body,
      example: example(SAMPLE.perDeliveredPaisa, t.models.commission.example),
      status: config.status.commission,
      feature: 'commission',
    },
    {
      key: 'hire',
      name: t.models.hire.name,
      who: <PriceText text={t.models.hire.who} payout={payout.who} />,
      body: t.models.hire.body,
      example: example(SAMPLE_HIRE_PAISA, t.models.hire.example, payout.hireExample),
      status: paidWorkLive(config) ? ('LIVE' as const) : ('EARLY_ACCESS' as const),
      feature: 'paid_work',
    },
    {
      key: 'billing',
      name: t.models.billing.name,
      who: t.models.billing.who,
      body: config.money.escrow_live ? <PriceText text={t.models.billing.escrow} payout={payout.billingEscrow} /> : t.models.billing.direct,
      example: null,
      status: null,
      feature: null,
    },
    {
      key: 'change',
      name: t.models.change.name,
      who: null,
      body: t.models.change.body,
      example: null,
      status: null,
      feature: null,
    },
  ];
  return (
    <section className={s.section} aria-labelledby="models-title" id="models">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.modelsEyebrow} title={t.modelsTitle} id="models-title" />
        <div className={s.explainGrid}>
          {cards.map((card) => (
            <article className={s.explainCard} key={card.key} aria-labelledby={`model-${card.key}`}>
              <div className={s.explainTop}>
                <h3 className={s.h3} id={`model-${card.key}`}>
                  {card.name}
                </h3>
                {card.status && card.feature ? <StatusBadge value={card.status} locale={locale} feature={card.feature} /> : null}
              </div>
              {card.who ? (
                <p className={s.explainWho}>
                  <strong>{t.whoLabel}:</strong> {card.who}
                </p>
              ) : null}
              <p className={s.body}>{card.body}</p>
              {card.example ? (
                <p className={s.example}>
                  <strong>{t.exampleLabel}</strong>
                  {card.example}
                </p>
              ) : null}
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

/** What every shop has for free. */
function Benefits({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.benefits;
  if (!config.pricing) return null;
  return (
    <section className={s.section} aria-labelledby="benefits-title" id="workstation">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="benefits-title" />
        <FreeList t={t} />
      </div>
    </section>
  );
}

/** Plans (PLANS_PROMPT.md Q3): Free, Growth and Pro side by side, and the calculator. */
function Plans({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.plans;
  if (choosable(config.pricing?.plans ?? []).length < 2) return null;
  return (
    <section className={s.section} aria-labelledby="plans-title" id="plans">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="plans-title" />
        <p className={s.lead}>{t.line}</p>
        <PlanTable t={t} />
      </div>
    </section>
  );
}

/** The packs on sale, and the order credit is used in. */
function Credits({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.credits;
  if (!config.pricing?.benefits.metered || !config.pricing.packs.length) return null;
  return (
    <section className={s.section} aria-labelledby="credits-title" id="credits">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="credits-title" />
        <p className={s.body}>{t.lead}</p>
        <PackTable t={t} />
      </div>
    </section>
  );
}

export function feesFaq(locale: SiteLocale): FaqItem[] {
  const t = siteCopy[locale].feesPage.faq;
  return [
    t.start,
    { q: t.creators.q, a: t.creators.a, payout: siteCopy[locale].payout.feesFaq, only: 'creatorFree' },
    t.returns,
    t.vat,
    t.courier,
  ];
}

/** Everything between the header and the footer; the clock test draws it at any moment. */
export function FeesBody({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage;
  return (
    <>
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <FeeTable locale={locale} config={config} variant="full" />
      {config.pricing ? (
        <section className={`${s.section} ${s.toneDark}`} aria-labelledby="fee-calc-title" id="calculator">
          <div className={`${s.wrap} ${s.calcGrid}`}>
            <div>
              <p className={s.eyebrow}>{t.calc.eyebrow}</p>
              <h2 className={s.h2} id="fee-calc-title">
                {t.calc.title}
              </h2>
              <p className={s.lead}>{t.calc.lead}</p>
            </div>
            <FeeCalc t={t.calc} />
          </div>
        </section>
      ) : null}
      <Plans locale={locale} config={config} />
      <Explainer locale={locale} config={config} />
      <Benefits locale={locale} config={config} />
      <Credits locale={locale} config={config} />
      <FAQ locale={locale} items={feesFaq(locale)} eyebrow={t.faqEyebrow} title={t.faqTitle} id="fees-faq" tone="band" />
    </>
  );
}

export async function FeesPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  return (
    <SiteShell locale={locale} config={config} path="/fees">
      <FeesBody locale={locale} config={config} />
    </SiteShell>
  );
}
