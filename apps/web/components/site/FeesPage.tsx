import { connection } from 'next/server';

import { money, percent } from '@/lib/network';
import { getSiteConfig } from '@/lib/site-api';
import { paidWorkLive, type SiteConfig } from '@/lib/site-config';
import { fillCopy, siteCopy, type SiteLocale } from '@/lib/site-copy';

import { FAQ } from './FAQ';
import { FeeTable } from './FeeTable';
import { PageHead, SectionHead } from './parts';
import { SiteShell } from './SiteChrome';
import { SAMPLE } from './Specimens';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S1b: ecomsbd.com/fees and /bn/fees. The fee table is the home's, from the
 * site config; the explainer's examples are worked out from the same fees, so
 * no number on this page is typed by hand. Without an answer from the API the
 * page explains the models and shows no numbers.
 */

/** A sample hire price for the example: one video segment. */
const SAMPLE_HIRE_PAISA = 300_000;

function share(paisa: number, bps: number): number {
  return Math.round((paisa * bps) / 10_000);
}

function Explainer({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage;
  const fees = config.fees;
  const free = config.plans.find((plan) => plan.code === 'free');
  const planName = free?.name ?? 'Free';
  const commissionExample =
    fees && free
      ? fillCopy(t.models.commission.example, {
          commission: money(SAMPLE.perDeliveredPaisa, locale),
          plan: planName,
          fee: money(share(SAMPLE.perDeliveredPaisa, fees.market_seller_bps.free), locale),
        })
      : null;
  const hireExample =
    fees && free
      ? fillCopy(t.models.hire.example, {
          price: money(SAMPLE_HIRE_PAISA, locale),
          plan: planName,
          sellerFee: money(share(SAMPLE_HIRE_PAISA, fees.hire_seller_bps.free), locale),
          creatorGets: money(SAMPLE_HIRE_PAISA - share(SAMPLE_HIRE_PAISA, fees.hire_creator_bps), locale),
        })
      : null;
  const cards = [
    {
      key: 'commission',
      name: t.models.commission.name,
      who: t.models.commission.who,
      body: t.models.commission.body,
      example: commissionExample,
      status: config.status.commission,
      feature: 'commission',
    },
    {
      key: 'hire',
      name: t.models.hire.name,
      who: t.models.hire.who,
      body: t.models.hire.body,
      example: hireExample,
      status: paidWorkLive(config) ? ('LIVE' as const) : ('EARLY_ACCESS' as const),
      feature: 'paid_work',
    },
    {
      key: 'plans',
      name: t.models.plans.name,
      who: t.models.plans.who,
      body: t.models.plans.body,
      example: null,
      status: null,
      feature: null,
    },
    {
      key: 'billing',
      name: t.models.billing.name,
      who: t.models.billing.who,
      body: config.money.escrow_live ? t.models.billing.escrow : t.models.billing.direct,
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
              <p className={s.explainWho}>
                <strong>{t.whoLabel}:</strong> {card.who}
              </p>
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

export function feesFaq(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].feesPage.faq;
  return [
    t.start,
    ...(config.fees
      ? [{ q: t.creators.q, a: fillCopy(t.creators.a, { fee: percent(config.fees.hire_creator_bps, locale) }) }]
      : []),
    t.returns,
    t.plan,
    t.courier,
  ];
}

export async function FeesPage({ locale }: { locale: SiteLocale }) {
  await connection();
  const config = await getSiteConfig();
  const t = siteCopy[locale].feesPage;
  return (
    <SiteShell locale={locale} config={config} path="/fees">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <FeeTable locale={locale} config={config} variant="full" />
      <Explainer locale={locale} config={config} />
      <FAQ
        locale={locale}
        items={feesFaq(locale, config)}
        eyebrow={t.faqEyebrow}
        title={t.faqTitle}
        id="fees-faq"
        tone="band"
      />
    </SiteShell>
  );
}
