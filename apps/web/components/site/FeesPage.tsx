
import { feeSum } from '@/lib/fees';
import { money, number } from '@/lib/network';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { paidWorkLive, type SiteConfig } from '@/lib/site-config';
import { fillCopy, siteCopy, type SiteLocale } from '@/lib/site-copy';

import { FAQ } from './FAQ';
import { FeeCalc } from './FeeCalc';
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

/** The Pricing Book gives the bonus for each ৳1,000 of creator deals. */
const BONUS_STEP_TAKA = 1000;

function Explainer({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage;
  const pricing = config.pricing;
  const example = (text: string, paisa: number) => {
    if (!pricing) return null;
    const sum = feeSum(paisa, pricing.seller_fee_bps);
    return fillCopy(text, { price: money(paisa, locale), fee: money(sum.feePaisa, locale), total: money(sum.totalPaisa, locale) });
  };
  const cards = [
    {
      key: 'commission',
      name: t.models.commission.name,
      who: t.models.commission.who,
      body: t.models.commission.body,
      example: example(t.models.commission.example, SAMPLE.perDeliveredPaisa),
      status: config.status.commission,
      feature: 'commission',
    },
    {
      key: 'hire',
      name: t.models.hire.name,
      who: t.models.hire.who,
      body: t.models.hire.body,
      example: example(t.models.hire.example, SAMPLE_HIRE_PAISA),
      status: paidWorkLive(config) ? ('LIVE' as const) : ('EARLY_ACCESS' as const),
      feature: 'paid_work',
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

/** What every shop has for free; SMS and calls as the Pricing Book says. */
function Benefits({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.benefits;
  const pricing = config.pricing;
  if (!pricing) return null;
  const { benefits, ad_bonus: bonus } = pricing;
  const messages = (count: number) => (benefits.metered ? fillCopy(t.monthly, { n: number(count, locale) }) : t.freeNow);
  const rows: [string, string][] = [
    [t.orders, t.unlimited],
    [t.couriers, t.unlimited],
    [t.team, t.unlimited],
    [t.reports, t.unlimited],
    [t.sms, messages(benefits.sms_segments)],
    [t.calls, messages(benefits.auto_calls)],
  ];
  return (
    <section className={s.section} aria-labelledby="benefits-title" id="workstation">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="benefits-title" />
        <dl className={`${s.planRows} ${s.explainCard}`}>
          {rows.map(([name, value]) => (
            <div className={s.planRow} key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {benefits.metered ? (
          <p className={s.body}>
            {fillCopy(t.bonus, {
              step: number(BONUS_STEP_TAKA, locale),
              sms: number(bonus.sms_per_1000, locale),
              calls: number(bonus.calls_per_1000, locale),
            })}
          </p>
        ) : null}
      </div>
    </section>
  );
}

export function feesFaq(locale: SiteLocale, config: SiteConfig): { q: string; a: string }[] {
  const t = siteCopy[locale].feesPage.faq;
  return [
    t.start,
    ...(config.pricing?.creator_fee_bps === 0 ? [t.creators] : []),
    t.returns,
    t.vat,
    t.courier,
  ];
}

export async function FeesPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].feesPage;
  return (
    <SiteShell locale={locale} config={config} path="/fees">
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
            <FeeCalc locale={locale} initialBps={config.pricing.seller_fee_bps} t={t.calc} />
          </div>
        </section>
      ) : null}
      <Explainer locale={locale} config={config} />
      <Benefits locale={locale} config={config} />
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
